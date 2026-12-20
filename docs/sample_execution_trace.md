# Sample execution trace

## Normal answer

Request: `Explain why persistent checkpoints matter in LangGraph.`

```text
START
  ingest: accepted the new user turn
  classify: routed to answer
  respond: generated the assistant reply
END
```

## Human approval route

Request: `Deploy the current project.`

```text
START
  ingest: accepted the new user turn
  classify: routed to approval
  approval: interrupt surfaced to the client
  [checkpoint saved, graph paused]
  human decision: deny
  approval: human denied the request
  respond: generated the assistant reply
END
```

The resume request uses the same `thread_id`, so the graph continues from the saved approval node instead of starting a new conversation.
