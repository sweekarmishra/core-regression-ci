// Core regression pipeline - runs on Windows and Linux Jenkins agents.
// Triggered by webhook (Generic Webhook Trigger plugin) on a new core image build or code commit.
// Agent needs: git and Python 3.10+ on PATH ("python" on Windows, "python3" on Linux).
// CORE_MODE=docker additionally needs docker + compose v2; the default "local" runs the mock core as a process.

// Every stage calls scripts/stage.py, so the same code runs here, locally and in GitHub Actions.
def runStage(String name) {
    if (isUnix()) {
        sh "python3 scripts/stage.py ${name}"
    } else {
        bat "python scripts\\stage.py ${name}"
    }
}

pipeline {
    agent any

    parameters {
        choice(name: 'CORE_MODE', choices: ['local', 'docker'],
               description: 'local = mock core as a Python process; docker = docker compose sandbox')
        booleanParam(name: 'INJECT_FAULT', defaultValue: false,
                     description: 'Make the core fail PDU sessions with NAS cause #19 (to demo a REJECTED release)')
    }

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
        CORE_MODE            = "${params.CORE_MODE ?: 'local'}"
        MOCK_INJECT_FAULT    = "${params.INJECT_FAULT ? '1' : '0'}"
        // Webhook value wins; else short commit; else "dev".
        IMAGE_TAG            = "${env.IMAGE_TAG_HOOK ?: (env.COMMIT_HOOK ? env.COMMIT_HOOK.take(8) : 'dev')}"
    }

    stages {
        stage('Checkout Code') {
            steps {
                checkout scm
                script { runStage('checkout') }   // venv, dependencies, unit tests of the tooling
            }
        }

        stage('Deploy Core Sandbox') {
            steps {
                script { runStage('deploy') }
            }
        }

        stage('Execute Automated Regression') {
            steps {
                // catchError: mark failed but keep going, so logs, report and teardown still happen.
                catchError(buildResult: 'FAILURE', stageResult: 'FAILURE') {
                    script { runStage('regression') }
                }
            }
        }

        stage('Parse Logs') {
            steps {
                catchError(buildResult: 'FAILURE', stageResult: 'FAILURE') {
                    script { runStage('parse') }
                }
            }
        }

        stage('Teardown Environment') {
            steps {
                script { runStage('teardown') }
            }
        }
    }

    post {
        always {
            // Safety net if an earlier stage aborted before Teardown (idempotent).
            script { runStage('teardown') }
            // Dashboard + RTM sign-off. Non-zero exit = REJECTED, which fails the build.
            script { runStage('report') }
            archiveArtifacts artifacts: 'artifacts/**', allowEmptyArchive: true, fingerprint: true
            // Optional (HTML Publisher plugin): publishHTML([reportDir: 'artifacts', reportFiles: 'dashboard.html', reportName: 'Core Regression Dashboard', keepAll: true, allowMissing: true, alwaysLinkToLastBuild: true])
        }
    }
}
