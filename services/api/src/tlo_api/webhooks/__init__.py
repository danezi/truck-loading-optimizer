"""Signed webhooks for tenants' systems (P2.20; IN-01; ADR-0053).

- :mod:`.signing`: the per-subscription secret and the ``TLO-Signature`` header;
- :mod:`.targets`: which addresses a webhook may reach (SSRF protection);
- :mod:`.events`: writing events into the outbox in the transaction of the change;
- :mod:`.delivery`: the worker that sends them, with retries and a dead-letter state;
- :mod:`.routes`: the ``/v1/webhooks`` routes of tenant-wide administrators.
"""
