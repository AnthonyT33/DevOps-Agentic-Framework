# Sums a subagent transcript (read with jq -R -s) into one dispatch-usage line.
# Args: $ts, $role, $agent. A streamed message repeats its message.id on every
# line (one content block per line), so tokens count once per id at its last
# occurrence and tool_use blocks count once per tool_use id.
def ms: (sub("\\.[0-9]+"; "") | fromdateiso8601 * 1000)
        + ((([capture("\\.(?<f>[0-9]+)") | .f][0] // "0") | ("0." + .) | tonumber * 1000 | round));
(split("\n") | map(fromjson? // empty)) as $lines
| ([$lines[] | select(.type == "assistant" and .message.id != null)]) as $assistant
| ($assistant | group_by(.message.id) | map(last)) as $msgs
| ([$lines[] | select(.timestamp != null) | .timestamp]) as $stamps
| select(($msgs | length) > 0)
| def sum(f): [$msgs[] | (.message.usage[f] // 0)] | add // 0;
  {ts: $ts, source: "subagent_transcript", agent_id: $agent, role: $role,
   model: ($assistant | last | .message.model // "unknown"),
   duration_ms: (if ($stamps | length) > 1 then (($stamps | last | ms) - ($stamps | first | ms)) else 0 end),
   tool_use_count: ([$assistant[] | .message.content[]? | select(.type == "tool_use") | .id] | unique | length),
   usage: {input_tokens: sum("input_tokens"), output_tokens: sum("output_tokens"),
           cache_creation_input_tokens: sum("cache_creation_input_tokens"),
           cache_read_input_tokens: sum("cache_read_input_tokens")}}
| .total_tokens = (.usage | add)
