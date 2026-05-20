# Account Check 404 — Evidence Bundle for Tink Support

This file collects the full diagnostic trace showing that the report ID
returned by Tink Link cannot be retrieved from the Tink backend, despite
the endpoint, scope and token all being correct.

## Application context

- App name:    JDT-poc
- Client ID:   `ba78c5ced6f44200af2fea3a2f52f4e8`
- Environment: Sandbox
- Bank used during Tink Link flow: Tink Demo Bank (UK)

## Step 1 — Tink Link callback (success)

The user completed Account Check Tink Link authorization successfully:

```
https://link.tink.com/1.0/account-check
  ?client_id=ba78c5ced6f44200af2fea3a2f52f4e8
  &redirect_uri=https%3A%2F%2Fconsole.tink.com%2Fcallback
  &market=GB&locale=en_US&state=poc
```

Redirected back to:

```
https://console.tink.com/callback
  ?account_verification_report_id=770075f9775d4465a34909ab7015474f
  &state=poc
```

## Step 2 — Obtain app token (success)

```
POST https://api.tink.com/api/v1/oauth/token
  client_id=...
  client_secret=...
  grant_type=client_credentials
  scope=account-verification-reports:read

200 OK  expires_in=1799
```

## Step 3 — Get report JSON (FAIL 404)

Following the official endpoint as documented in
https://github.com/tink-ab/tink-postman (AccountCheck.postman_collection.json):

```
GET https://api.tink.com/api/v1/account-verification-reports/770075f9775d4465a34909ab7015474f
Authorization: Bearer <token from step 2>

HTTP/2 404
content-length: 0
x-request-id: d7717136-62b2-9ee9-b62f-8d7af39c6af9
```

## Step 4 — Get report PDF (FAIL 404)

Same endpoint, /pdf variant:

```
GET https://api.tink.com/api/v1/account-verification-reports/770075f9775d4465a34909ab7015474f/pdf?template=standard-1.0
Authorization: Bearer <token from step 2>

HTTP/2 404
content-length: 0
x-request-id: 502c9dfe-89bd-9ae3-9f71-978e2fc1810e
```

## Control — Income Check (success)

The exact same client/secret, going through Tink Link income-check flow
and following the same pattern, succeeded:

```
GET https://api.tink.com/v2/income-checks/f9f5ac69a9b14a3c9f5f7d6187beded2
Authorization: Bearer <token, scope=income-checks:readonly>

HTTP/2 200  latency 670 ms
```

→ This confirms the issue is specific to the Account Check report ID,
not to the auth layer.

## Hypothesis

Tink Link authorization completed and a UUID was emitted on the
callback, but the report was not persisted on the Tink Sandbox backend.
Please investigate with the two `x-request-id` values above.