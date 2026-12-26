# Webhooks

A webhook tells your system when something happens in TLO, so you do not have to poll. TLO
sends an HTTP `POST` to an HTTPS address you run.

## Events

| Event | When | `data` |
| --- | --- | --- |
| `plan.ready` | A plan was computed, checked by the independent validator and stored | `plan_id`, `status` (e.g. `validated`), `vehicle_id`, `load_list_id` |
| `loading.finished` | A load was signed off at the dock (available with the field module) | identifiers and states only |

Events carry identifiers and states only, never names, addresses or the lines of a load.
Read what you need with your API key (for example `GET /v1/plans/{plan_id}`, scope
`plans:read`).

The body of every request:

```json
{
  "id": "6f1d1c9e-...",
  "type": "plan.ready",
  "created_at": "2026-12-26T10:00:00.123456Z",
  "data": {"plan_id": "...", "status": "validated", "vehicle_id": "...", "load_list_id": "..."}
}
```

## Setting up a webhook

An administrator of all sites of your company subscribes your address in TLO, under
**Settings → Manage API keys and webhooks → Webhooks** (or with `POST /v1/webhooks`): a label
for your system, the address and the events. The answer shows the webhook's **secret**
(`whsec_...`) once. Store it in your secret store.

The address must be:

- `https://`, reachable on the internet, on port 443 or a port from 1024 up;
- a full domain name (`hooks.example.com`), not an IP address of a private network;
- without user name or password, and **without credentials in the path or query**: the
  address is kept in TLO's audit trail. Check the signature instead (below).

## Verifying a request

Check every request before you trust it. The `TLO-Signature` header looks like this:

```http
TLO-Signature: t=1798243200,v1=5257a869e7ecebeda32affa62cdca3fa51cad7e77a0e56ff536d0ce8e108d8bd
```

1. Read the **raw body** as bytes, before any JSON parsing.
2. Compute HMAC-SHA256 over `t`, a dot, then the raw body (`"1798243200." + body`), as
   lowercase hex. The key is **the whole secret, `whsec_` included, as UTF-8 bytes** (do not
   strip the prefix or decode the rest).
3. Compare it with `v1` **in constant time**. Refuse the request when they differ.
4. Refuse a `t` more than **5 minutes** away from your clock (a replayed old request).
5. Answer `2xx` quickly (within 10 seconds) and do the work afterwards.

=== "Python"

    ```python
    --8<-- "integration/samples/python/verify_webhook.py"
    ```

=== "TypeScript"

    ```ts
    --8<-- "integration/samples/typescript/verify-webhook.ts"
    ```

Both verifiers are run in CI against real deliveries of the API: a genuine request passes; a
changed body, another secret or an old timestamp are refused.

## Delivery, retries and duplicates

- Each request also carries `TLO-Event-Id` (the `id` of the body) and `TLO-Event-Type`.
- Only a `2xx` answer counts as delivered. Redirects are not followed.
- A failed delivery (an error status, no answer within 10 seconds, a TLS or network error)
  is retried after 1 minute, 5 minutes, 30 minutes, 2 hours, 6 hours and 12 hours. After the
  7th attempt it is marked dead.
- Delivery is **at least once**: the same event can arrive twice (after a retry, a resend or
  a restart of TLO). Store the `TLO-Event-Id` of the events you handled and ignore repeats.
- Events can arrive out of order. Read the current state with the API when order matters.

An administrator can read the delivery log of a webhook (in TLO: open the webhook; or
`GET /v1/webhooks/{subscription_id}/deliveries`, the last 30 days) and send a delivered or dead
event again (**Send again**, or `POST /v1/webhooks/deliveries/{delivery_id}/resend`, same event
identifier).

## Rotating the secret

**New secret** in TLO (`POST /v1/webhooks/{subscription_id}/rotate-secret`) returns a new
secret. The old one stops at
once, so deploy the new secret to your receiver promptly: deliveries that fail meanwhile are
retried for about 21 hours. A webhook that is no longer needed is disabled (**Disable**, or
`POST /v1/webhooks/{subscription_id}/disable`); pending events are then not sent.

The design and its security measures are recorded in
[ADR-0053](../adr/0053-signed-webhooks.md).
