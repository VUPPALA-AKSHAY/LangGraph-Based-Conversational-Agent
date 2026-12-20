# Architecture notes

Atlas separates the graph runtime from the HTTP layer. `main.py` validates requests and serializes responses. `atlas/graph.py` owns the state machine and checkpoint lifecycle. `atlas/llm.py` is the provider boundary. The frontend receives snapshots instead of reconstructing graph state on its own.

The graph deliberately keeps routing inspectable. A request containing action words such as `deploy`, `send`, or `delete` enters the approval route. Planning words such as `plan` or `roadmap` enter the normal response route with a planning-oriented intent recorded in state.
