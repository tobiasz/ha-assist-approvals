# Assist Approvals

**Human approval for actions an AI assistant wants to take in Home Assistant.**

Home Assistant runs every tool call of a conversation agent right away. That is fine for lights, but not for a
front door, a gate or an alarm panel. Assist Approvals adds a tool set for the assistant in which protected devices
can only be **proposed**: Home Assistant sends an approval request with **Approve / Reject** buttons to the phones
of the people you choose, and performs the action only after someone approves it. If nobody does, the request
expires and nothing happens.

It works with any conversation agent that supports Home Assistant's AI tools (OpenAI, Anthropic, Google, Ollama
and others), in the Assist dialog, from voice satellites and over the MCP server.

> **Status: beta (0.1).** Used daily on Home Assistant 2026.12 with the Anthropic agent and the Home Assistant
> app on iOS; the automated tests run on Home Assistant 2026.10 (the minimum version). Android is not tested yet;
> reports are welcome.

## How it works

1. You ask the assistant: *"Open the gate, the courier is here."*
2. The model calls `propose_action` (entity, action, reason). Nothing happens yet; the assistant tells you that
   approval is needed and where the request went.
3. Approvers get a notification: *"Anna: Driveway gate: open? (courier is here) Expires in 60 s."* with
   **Approve** and **Reject**.
4. On **Approve**, Home Assistant performs the action **in the approver's context**, so the logbook shows who did it,
   and notifies the phones with the outcome. **Reject** or no answer: nothing is done.

Every request and decision is written to the logbook, fired as an event and shown by a sensor.

## Installation

1. HACS → Integrations → ⋮ → Custom repositories → add `https://github.com/tobiasz/ha-assist-approvals`
   (category: Integration), install **Assist Approvals** and restart Home Assistant.
   Manual: copy `custom_components/assist_approvals` into your `config/custom_components/` and restart.
2. Settings → Devices & services → Add integration → **Assist Approvals**.
3. In your conversation agent's settings, under **AI tools**, enable **Assist Approvals** (next to Device control).
4. **Stop exposing the protected devices to voice assistants** (Settings → Voice assistants → Expose). Otherwise
   local commands ("Prefer handling commands locally") and the Device control tools can still operate them
   without approval. The integration raises a Repairs issue for every protected entity that is still exposed.

## Settings

| Setting | Meaning |
|---|---|
| Devices that need approval | Locks, covers (gates, garage and front doors), alarm panels, valves, scripts, buttons, switches, sirens, lights, input booleans. |
| Also devices with these labels | For example a label "needs approval" on scripts. |
| Who can approve | Home Assistant users. Only they can approve, from their phone or with the `approve` action. |
| Phones that get requests | Empty: all Home Assistant app devices of the approvers. Choose them when, for example, a child's tablet is signed in with a parent's account. |
| An approver who asks approves their own request | On (default): the request goes only to the requester's phones. Off: always to all approvers. A request from anyone else (a child, a voice satellite without a user) always goes to all approvers. |
| Approving needs an unlocked phone | Off by default. On iOS the Home Assistant app hides buttons that require authentication in its in-app alert and on Apple Watch, and after Face ID it may open the app without approving. |
| Time to approve | 15–600 s, default 60 s. |

Notifications use the language of the conversation (English and Polish included; other languages fall back to
English). Translations are welcome.

## What the assistant gets

- `propose_action(entity_id, action, reason?)`: creates a request. Returns `status: pending`, the request id, the
  time left and the phones it went to.
- `approval_status(id?)`: status of requests (pending, approved, failed, rejected, expired) with each device's
  current state.
- Instructions listing the protected devices, their state and their allowed actions.

## Actions, events, sensor

- `assist_approvals.approve` / `assist_approvals.reject` with `id`: decide from a dashboard or a chat card. The
  caller must be an approver (the action's user context is checked).
- Events `assist_approvals_requested` and `assist_approvals_decided` with the request as data.
- `sensor.pending_approvals`: number of pending requests; attributes `pending` (list) and `last_decision`.

## Security model and limits

What it protects against: the model misunderstanding a request, acting on its own, or being talked into an action
by text it read (for example a calendar entry or a web page). A person always confirms the exact device and action
out of band.

- Each phone receives its own random token in the buttons; an approval counts only when the token matches a phone
  that received the request and the phone's account is an approver.
- Requests expire; at most 5 can be pending at once; a duplicate request returns the pending one.
- The action runs with the approver's user context.

What it does **not** protect against:

- Entities that are still exposed to voice assistants (see Repairs), sentence-trigger automations and any other path
  that does not go through the model.
- The **Home Assistant** (admin) AI tool set, which can call any action, including `assist_approvals.approve`. Do not
  enable it for an agent you want to restrict.
- Someone who has an approver's unlocked phone (or a locked one, while "unlocked phone" is off) during the time to
  approve.
- Pending requests are kept in memory; a restart drops them (nothing is executed).

## Roadmap

- Android testing.
- A chat card for dashboards: streaming answers, tool trace, approve/reject buttons in the conversation.
- An optional persistent audit log of requests and decisions.

## Development

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest
```

## License

MIT
