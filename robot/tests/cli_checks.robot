*** Settings ***
Documentation     Node CLI checks over SSH (paramiko). Skipped unless CLI_HOST is set,
...               e.g.  robot --variable CLI_HOST:10.0.0.5 --variable CLI_USER:ops ...
Library           ../libraries/CliLibrary.py
Suite Setup       Connect To Node If Configured
Suite Teardown    Close Node Connection
Test Tags         regression    cli

*** Variables ***
${CLI_HOST}               ${EMPTY}
${CLI_USER}               ${EMPTY}
${CLI_PASSWORD}           ${EMPTY}
${CLI_KEY_FILE}           ${EMPTY}
${CLI_HEALTH_COMMAND}     uptime

*** Test Cases ***
Node CLI Answers Commands
    [Tags]    REQ-CLI-001
    ${out}=    Run Remote Command    ${CLI_HEALTH_COMMAND}
    Should Not Be Empty    ${out}

*** Keywords ***
Connect To Node If Configured
    Skip If    '${CLI_HOST}' == ''    CLI_HOST not set - SSH CLI checks skipped.
    Connect To Node    ${CLI_HOST}    ${CLI_USER}    password=${CLI_PASSWORD}    key_file=${CLI_KEY_FILE}
