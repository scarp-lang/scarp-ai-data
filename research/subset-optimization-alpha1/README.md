# Exact subset optimization on four items

A radix-eight word stores four item attributes. A bit mask identifies a
subset by item index; equal weights do not turn items into duplicates.
The four tasks compute signed subset-sum count and minimum-cardinality witness,
unordered two-way balanced partitions (item zero breaks label symmetry),
knapsack value/weight/mask ties, and all Pareto-optimal masks. Equal-cost,
equal-value configurations are retained in the frontier.

The reference enumerates tuple combinations and forms a weight-sorted frontier
by strict improvements. All Scarp validation uses the pinned Linux release.
Review gates remain pending; these tasks are not published.
