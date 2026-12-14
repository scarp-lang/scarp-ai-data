# Exact polynomials over GF(5)

A candidate word encodes four low-to-high coefficients as base-five digits;
for example 6 denotes (x+1), not 6 modulo five. Inputs are bounded to
0–624. The inverse task additionally needs a nonconstant modulus. Four
standalone candidates exercise algebra over the finite field rather than
integer arithmetic with the encoded words.

- **Division** returns the encoded quotient and reduced remainder. A
  nonmonic divisor uses the inverse of its leading coefficient.
- **GCD** returns the unique monic representative, or zero for two zero
  operands. A nonzero constant has monic representative one.
- **Roots** returns two five-bit masks: all field roots and the subset with
  multiplicity at least two. The zero polynomial sets both masks entirely.
- **Inverse** returns a reduced polynomial inverse when the modulus and
  operand are coprime; a nonunit has no inverse.

The verifier uses ordinary coefficient lists, exhaustively enumerates monic
common divisors and inverse residues when appropriate, and checks repeated
roots by division by a squared linear factor rather than differentiation.
Its deterministic generated cases are evidence, not authored fixtures.
Two compiling wrong alternatives per operation must produce differing
normal results. Programs and interpretation are pinned to the official
Linux x86-64 Scarp v0.0.8-alpha.1 build. Nothing is distributed or promoted;
validation and licensing review remain pending.
