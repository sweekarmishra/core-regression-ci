*** Settings ***
Documentation     PDU session establishment and release (TS 23.502 4.3.2 / 4.3.4).
Resource          ../resources/CoreKeywords.resource
Suite Setup       Open Core Session
Suite Teardown    Close Core Session
Test Tags         regression    pdu-session

*** Test Cases ***
Establish Internet PDU Session
    [Tags]    REQ-PDU-001    smoke
    Register UE    imsi-001010000000002
    ${resp}=    Establish PDU Session    imsi-001010000000002    internet
    ${ctx}=    Set Variable    ${resp.json()}
    Should Be Equal    ${ctx}[dnn]    internet
    Should Match Regexp    ${ctx}[ipv4]    ^10\\.60\\.0\\.\\d+$
    Should Not Be Empty    ${resp.headers}[Location]

Establish IMS PDU Session
    [Tags]    REQ-PDU-002
    Register UE    imsi-001010000000003
    ${resp}=    Establish PDU Session    imsi-001010000000003    ims
    Should Be Equal    ${resp.json()}[dnn]    ims

Unknown DNN Is Rejected
    [Documentation]    Expected to log NAS 5GSM cause #27 (a warning, not a release blocker).
    [Tags]    REQ-PDU-003
    Register UE    imsi-001010000000004
    ${resp}=    Establish PDU Session    imsi-001010000000004    private.corp    expected_status=403
    Should Be Equal    ${resp.json()}[cause]    DNN_NOT_SUPPORTED

Release Frees The SM Context
    [Tags]    REQ-PDU-004
    Register UE    imsi-001010000000005
    ${resp}=    Establish PDU Session    imsi-001010000000005    internet
    ${ref}=    Set Variable    ${resp.json()}[smContextRef]
    Release PDU Session    ${ref}
    GET On Session    core    ${SM_CONTEXTS_PATH}/${ref}    expected_status=404

Unregistered UE Cannot Open A Session
    [Tags]    REQ-PDU-005
    ${resp}=    Establish PDU Session    imsi-001010000000006    internet    expected_status=403
    Should Be Equal    ${resp.json()}[cause]    UE_NOT_REGISTERED
