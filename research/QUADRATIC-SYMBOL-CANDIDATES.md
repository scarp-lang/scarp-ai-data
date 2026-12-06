# Quadratic-symbol candidates for published v0.0.8-alpha.1

Three tasks distinguish verifying a square witness, applying Euler's
criterion with a supplied prime, and multiplying the symbols of supplied
prime factors. A Jacobi value of +1 for a composite modulus is not a square
certificate: 2 has Jacobi value +1 modulo 15, but no square root modulo 15.
The supplied primes are preconditions, not outputs of a primality test.

```text
python research/quadratic_symbols_corpus.py check
python research/quadratic_symbols_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report quadratic-symbol-evidence.json
```

The references use only published alpha.1 arithmetic, not the experimental
development-only `bigint_jacobi` intrinsic. The candidate corpus is separately
validated on Linux x86-64 and is not a licensing approval or release promotion.
