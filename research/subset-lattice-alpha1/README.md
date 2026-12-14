# Exact algebra on a three-feature subset lattice

Each of eight positions represents one subset of three named features. An
integer index encodes membership bits. Candidate programs use immutable Scarp
fixed arrays and signed exact arithmetic over bounded inputs.

The zeta transform sums over every submask; Möbius inversion recovers the
original coefficients. In disjoint convolution, the two source subsets must
be disjoint and produce their union. In OR convolution the two may overlap;
a pointwise product of transformed inputs is inverted to recover exact union
buckets. The different overlap rules are observable even when only one
singleton coefficient is nonzero.

The verifier enumerates feature sets directly instead of reproducing the
butterfly or descending-submask traversal, and checks the original arrays
remain bit-for-bit unchanged. Run
`python3 tools/check_subset_lattice_candidates.py --archive PATH --report REPORT.json`
using the checksum-pinned published Linux x86-64 Scarp 0.0.8-alpha.1.
Local verification does not alter pending licensing or promotion gates and
is not a claim of hosted CI, Docker isolation, or cross-platform testing.
