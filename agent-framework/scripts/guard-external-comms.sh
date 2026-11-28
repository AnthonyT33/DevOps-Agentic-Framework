#!/bin/bash
# PreToolUse hook (matcher: "mcp__(claude_ai_|plugin_[A-Za-z0-9_-]+_)?(Gmail|Resend|Google_Drive|Google_Calendar|gmail|resend|google-drive|google-calendar)__.*")
# wired at the top level in .claude/settings.json: only the `comms` role may
# send or publish anything outside this project, and even then every send or
# calendar write asks the human owner first. Every other caller (the orchestrating
# session, which has no agent_type on its own tool calls, a general-purpose
# agent, marketing, any specialist) may read, search and draft, but not
# communicate externally.
#
# Why this exists (2026-10-10): connectors are
# account-wide, so any session carried tools that can email or invite
# attendees, while routinely reading untrusted text (PR comments, review-bot
# output, web pages, shared memory). One successful prompt injection in such a
# session could exfiltrate data or send phishing from the company's domain.
# Separation of duties: the roles that read untrusted content (marketing's web
# research, the orchestrator's PR/CI reading) do not hold send tools; the
# comms role holds send tools but never reads the inbox (inbound mail is
# attacker-controlled), and transmits only text the human owner approved.
#
# Decisions (tool names are matched by allowlist; an unlisted tool is blocked):
#   Gmail drafts, Resend outbound-status reads, Calendar reads, Drive reads/
#   create/update/copy (an explicit allowlist) .... allowed for everyone
#   Resend inbound-mail reads (names containing inbox or received) ..
#                                              allowed for everyone except comms
#   Gmail inbound reads (search_threads, get_thread, get_message,
#   list_labels) .................................. allowed for everyone except comms
#   Resend account/admin actions (api keys, domains, domain claims, webhooks,
#   oauth grants, inbox create/update/remove, templates)
#                                              blocked for everyone, comms included
#   Gmail send/reply/forward, other Resend writes (send/draft class), Calendar writes
#                                              blocked, except comms: asks the human owner
#   Gmail label/trash/spam/draft-delete housekeeping, every Drive tool not on
#   the allowlist (share, trash, delete, move, permissions, publish)
#                                              blocked for everyone, comms included
#
# All three tool-name forms are treated identically: mcp__Gmail__x,
# mcp__claude_ai_Gmail__x, and the plugin form mcp__plugin_<plugin>_<server>__x
# (e.g. mcp__plugin_small-business_gmail__send_message), whose server part is
# lowercase and hyphenated (gmail, google-calendar, google-drive, resend) and
# is mapped onto Gmail/Google_Calendar/Google_Drive/Resend. The matcher above
# must cover the plugin form too, or those tools never reach this hook. A
# plugin server not in that list stays unrecognised and is blocked. The
# agent_type match is exact and case-sensitive. Unreadable input fails
# closed (exit 2).
#
# Limits: an agent that can edit .claude/settings.json can remove the hook
# (accepted risk: hooks are guardrails, not a security boundary); this is an accident guardrail, not a security
# boundary. Wired at settings.json level, not agent frontmatter, for the same
# reason as block-subagent-push.sh.

fail() {
  echo "Blocked: guard-external-comms.sh $1" >&2
  exit 2
}

command -v jq >/dev/null 2>&1 || fail "cannot run: jq is not installed, so the call cannot be classified."

INPUT=$(cat)

TOOL=$(printf '%s' "$INPUT" | jq -r '.tool_name // empty') || fail "could not parse the hook payload as JSON."
[ -n "$TOOL" ] || fail "payload has no tool_name."
AGENT=$(printf '%s' "$INPUT" | jq -r '.agent_type // empty') || fail "could not read agent_type."

case "$TOOL" in
  mcp__claude_ai_*) TOOL="mcp__${TOOL#mcp__claude_ai_}" ;;
  mcp__plugin_*__*)
    # mcp__plugin_<plugin>_<server>__<tool>. The plugin name may itself contain
    # '_' or '-', so match the server by suffix rather than splitting on '_'.
    PSEG="${TOOL#mcp__plugin_}"; PSEG="${PSEG%%__*}"   # small-business_gmail
    PACTION="${TOOL#mcp__plugin_*__}"                   # send_message
    case "${PSEG,,}" in
      *_gmail) PSERVER=Gmail ;;
      *_google-calendar | *_google_calendar) PSERVER=Google_Calendar ;;
      *_google-drive | *_google_drive) PSERVER=Google_Drive ;;
      *_resend) PSERVER=Resend ;;
      *) PSERVER="plugin_${PSEG}" ;;                    # unknown: blocked below
    esac
    TOOL="mcp__${PSERVER}__${PACTION}" ;;
esac

NAME="${TOOL#mcp__}"        # e.g. Gmail__send_message
SERVER="${NAME%%__*}"       # Gmail
ACTION="${NAME#*__}"        # send_message

# OTHERS: decision for every role except comms; COMMS: decision for comms.
OTHERS=block
COMMS=block
case "$SERVER" in
  Gmail)
    case "$ACTION" in
      send_message | send_* | reply | reply_* | forward | forward_*) COMMS=ask ;;
      search_threads | get_thread | get_message | list_labels) OTHERS=allow ;;
      create_draft | update_draft | get_draft | list_drafts) OTHERS=allow; COMMS=allow ;;
    esac ;;
  Resend)
    case "$ACTION" in
      # Account/admin-class actions: blocked for every role, comms included
      # (OTHERS and COMMS stay "block"). A human does these by hand.
      create-api-key | update-api-key | remove-api-key | \
      create-domain | update-domain | remove-domain | verify-domain | \
      create-domain-claim | verify-domain-claim | \
      create-webhook | update-webhook | remove-webhook | rotate-webhook-signing-secret | replay-webhook-event | \
      revoke-oauth-grant | \
      create-inbox | update-inbox | remove-inbox | update-inbox-agent | \
      create-template | update-template | remove-template | publish-template | duplicate-template | compose-template) ;;
      get-*inbox* | list-*inbox* | search-*inbox* | get-*received* | list-*received* | search-*received*) OTHERS=allow ;;
      get-* | list-* | search-* | get_more_tools | connect-to-editor | disconnect-from-editor) OTHERS=allow; COMMS=allow ;;
      *) COMMS=ask ;;
    esac ;;
  Google_Calendar)
    case "$ACTION" in
      list_* | get_* | search_* | suggest_time) OTHERS=allow; COMMS=allow ;;
      create_event | update_event | delete_event | respond_to_event) COMMS=ask ;;
    esac ;;
  Google_Drive)
    case "$ACTION" in
      search_files | read_file_content | get_file_metadata | list_recent_files | download_file_content | get_file_permissions | \
      create_file | update_file | copy_file) OTHERS=allow; COMMS=allow ;;
    esac ;;
esac

if [ "$AGENT" = "comms" ]; then
  DECISION="$COMMS"
else
  DECISION="$OTHERS"
fi

case "$DECISION" in
  allow) exit 0 ;;
  ask)
    cat <<JSON
{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"comms is about to send or write outside the project: ${SERVER} ${ACTION}. Approve only if you approved this exact text and these recipients."}}
JSON
    exit 0 ;;
esac

if [ "$AGENT" = "comms" ]; then
  echo "Blocked: no role may use this tool, and comms may not read the inbox or manage mailbox labels (${SERVER}: ${ACTION}). Drive sharing and trashing, label management and trash/spam marks are done by the human owner by hand." >&2
else
  echo "Blocked: only the comms role may send or write outside the project, and only after the human owner approves (${SERVER}: ${ACTION}). Reading, searching and drafting are fine. Dispatch the comms agent with the exact approved text, the recipients and the human owner's approval. See CLAUDE.md 'Who does what: the orchestrator and the agent roster'." >&2
fi
exit 2
