# Atomic inventory-bin transfers for Scarp v0.0.8-alpha.1

This candidate applies a sequence of requests to an immutable fixed-size
stock snapshot. It distinguishes bad indices, bad quantities, insufficient
stock, same-bin requests, full destinations, and successful transfers.
A rejection leaves both bins untouched. Each accepted request is visible
to the next request, but the original stock remains unchanged.

The 15 cases include both signed endpoints, full destinations,
multi-step circulation and exact capacity. The implementation tests
remaining room before adding stock, so a rejected attempt need not
overflow the legacy integer type. The Python oracle uses unbounded
integers to form a candidate snapshot and commit it only after validation.

~~~sh
python research/inventory_transfers_corpus.py check
python research/inventory_transfers_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report transfers-evidence.json
python research/inventory_transfers_corpus.py replay --report transfers-evidence.json
~~~

Published Linux interpreter validation is separate from native parity,
Docker execution, licensing review and candidate promotion.
