// Core regression pipeline.
// Triggered by webhook (Generic Webhook Trigger plugin) on a new core image build or code commit.
// Requires on the agent: docker + compose v2, python3 (venv), git.
pipeline {
    agent any

    options {
        timestamps()
        timeout(time: 30, unit: 'MINUTES')
        disableConcurrentBuilds()          // one sandbox port, one run at a time
        buildDiscarder(logRotator(numToKeepStr: '30'))
    }

    triggers {
        GenericTrigger(
            // Fields pulled from the webhook JSON body (adjust to your registry/SCM payload).
            genericVariables: [
                [key: 'IMAGE_TAG_HOOK', value: '$.image_tag', defaultValue: ''],
                [key: 'COMMIT_HOOK',    value: '$.commit',    defaultValue: ''],
                [key: 'REF_HOOK',       value: '$.ref',       defaultValue: '']
            ],
            // Webhook URL: http://<jenkins>/generic-webhook-trigger/invoke?token=core-regression
            token: 'core-regression',
            causeString: 'Webhook: image=$IMAGE_TAG_HOOK commit=$COMMIT_HOOK',
            printContributedVariables: true,
            printPostContent: false
        )
        // Fallback if webhooks are unreachable: poll SCM every 5 min (pipeline-from-SCM only).
        pollSCM('H/5 * * * *')
    }

    environment {
        CORE_PORT            = '18080'
        COMPOSE_PROJECT_NAME = "core-ci-${env.BUILD_NUMBER}"
        // Webhook value wins; else short commit; else "dev".
        IMAGE_TAG            = "${env.IMAGE_TAG_HOOK ?: (env.COMMIT_HOOK ? env.COMMIT_HOOK.take(8) : 'dev')}"
    }

    stages {
        stage('Checkout Code') {
            steps {
                checkout scm
                sh 'rm -rf artifacts && mkdir -p artifacts'
                sh 'scripts/bootstrap.sh'
                sh '.venv/bin/python -m pytest -q'   // fail fast if the tooling itself is broken
            }
        }

        stage('Deploy Core Sandbox') {
            steps {
                sh 'scripts/deploy_sandbox.sh'
            }
        }

        stage('Execute Automated Regression') {
            steps {
                // catchError: mark failed but keep going, so logs, report and teardown still happen.
                catchError(buildResult: 'FAILURE', stageResult: 'FAILURE') {
                    sh 'scripts/run_regression.sh'
                }
            }
        }

        stage('Parse Logs') {
            steps {
                sh 'scripts/collect_logs.sh'
                catchError(buildResult: 'FAILURE', stageResult: 'FAILURE') {
                    sh '.venv/bin/python -m tools.log_parser artifacts/core.log --out artifacts/findings.json'
                }
            }
        }

        stage('Teardown Environment') {
            steps {
                sh 'scripts/teardown.sh'
            }
        }
    }

    post {
        always {
            // Safety net if an earlier stage aborted before Teardown (idempotent).
            sh 'scripts/teardown.sh || true'
            // Dashboard + RTM sign-off. Non-zero exit = REJECTED, which fails the build.
            sh '''.venv/bin/python -m tools.rtm_report \
                    --robot-output artifacts/robot/output.xml \
                    --requirements config/requirements.yaml \
                    --findings artifacts/findings.json \
                    --html artifacts/dashboard.html --json artifacts/rtm.json \
                    --build "$BUILD_NUMBER" --image-tag "$IMAGE_TAG"'''
            archiveArtifacts artifacts: 'artifacts/**', allowEmptyArchive: true, fingerprint: true
            // Optional (HTML Publisher plugin): publishHTML([reportDir: 'artifacts', reportFiles: 'dashboard.html', reportName: 'Core Regression Dashboard', keepAll: true, allowMissing: true, alwaysLinkToLastBuild: true])
            // Optional (Robot Framework plugin): robot outputPath: 'artifacts/robot'
        }
    }
}
