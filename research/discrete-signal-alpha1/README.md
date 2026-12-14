# Four-sample exact signals

A radix-eight token encodes the samples in index order from the
least-significant digit; subtract three from each digit. This small integer
domain permits exact circular convolution, all shift alignment ties,
an unnormalized two-level Haar transform, and validated inverse reconstruction.
Alignment compares a left shift of the second signal against the first and
returns squared distance, count of minimizers and earliest shift.
The Haar tuple is (total, difference of pair sums, first pair difference,
second pair difference); the inverse rejects incompatible parity and samples
outside the encoded range. Candidates are not published or promoted.
