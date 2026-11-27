*** Settings ***
Documentation     Sandbox liveness.
Resource          ../resources/CoreKeywords.resource
Suite Setup       Open Core Session
Suite Teardown    Close Core Session
Test Tags         regression    smoke

*** Test Cases ***
Core Reports Healthy
    [Documentation]    The core answers /health with status UP.
    [Tags]    REQ-SYS-001
    ${resp}=    GET On Session    core    /health    expected_status=200
    Should Be Equal    ${resp.json()}[status]    UP
