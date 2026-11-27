*** Settings ***
Documentation     Shared keywords for the core SBI regression suites.
Library           RequestsLibrary
Library           Collections

*** Variables ***
${CORE_URL}              http://localhost:18080
${REGISTER_PATH}         /namf-comm/v1/ue-contexts/registration
${SM_CONTEXTS_PATH}      /nsmf-pdusession/v1/sm-contexts
${HEALTH_TIMEOUT}        60s

*** Keywords ***
Open Core Session
    [Documentation]    Create the HTTP session and wait until the core answers its health check.
    Create Session    core    ${CORE_URL}
    Wait Until Keyword Succeeds    ${HEALTH_TIMEOUT}    2s    Core Should Be Healthy

Core Should Be Healthy
    ${resp}=    GET On Session    core    /health    expected_status=200
    Should Be Equal    ${resp.json()}[status]    UP

Close Core Session
    Delete All Sessions

Register UE
    [Arguments]    ${supi}    ${expected_status}=201
    &{body}=    Create Dictionary    supi=${supi}
    ${resp}=    POST On Session    core    ${REGISTER_PATH}    json=${body}    expected_status=any
    Status Should Be    ${expected_status}    ${resp}
    RETURN    ${resp}

Establish PDU Session
    [Arguments]    ${supi}    ${dnn}    ${expected_status}=201
    &{body}=    Create Dictionary    supi=${supi}    dnn=${dnn}
    ${resp}=    POST On Session    core    ${SM_CONTEXTS_PATH}    json=${body}    expected_status=any
    Status Should Be    ${expected_status}    ${resp}
    RETURN    ${resp}

Release PDU Session
    [Arguments]    ${sm_context_ref}    ${expected_status}=204
    ${resp}=    DELETE On Session    core    ${SM_CONTEXTS_PATH}/${sm_context_ref}    expected_status=any
    Status Should Be    ${expected_status}    ${resp}
    RETURN    ${resp}
