*** Settings ***
Documentation     UE registration (TS 23.502 4.2.2.2).
Resource          ../resources/CoreKeywords.resource
Suite Setup       Open Core Session
Suite Teardown    Close Core Session
Test Tags         regression    registration

*** Test Cases ***
Valid UE Registers Successfully
    [Documentation]    A UE with a well-formed SUPI is accepted.
    [Tags]    REQ-REG-001    smoke
    ${resp}=    Register UE    imsi-001010000000001
    Should Be Equal    ${resp.json()}[registrationState]    REGISTERED

Illegal UE Is Rejected
    [Documentation]    An IMSI from an unknown PLMN is rejected (NAS 5GMM cause #3).
    [Tags]    REQ-REG-002
    ${resp}=    Register UE    imsi-999990000000001    expected_status=403
    Should Be Equal    ${resp.json()}[cause]    ILLEGAL_UE

Malformed SUPI Is Rejected
    [Documentation]    An identifier that is not an IMSI-form SUPI is rejected.
    [Tags]    REQ-REG-002
    Register UE    not-a-supi    expected_status=403
