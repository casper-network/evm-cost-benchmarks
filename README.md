# EVM cost benchmarks on Casper

Reproducible cost comparisons for Ethereum applications running unmodified on Casper's EVM.
Each benchmark proves gas parity against a stock Ethereum EVM, then prices the application's real
Ethereum mainnet history at Casper's protocol-fixed gas price.

| Benchmark | What it answers |
|---|---|
| [`aave-v4/`](aave-v4/) | Algorand Foundation's Aave V4 cost comparison (Ethereum vs Algorand, Dec 2026), with Casper added |

## Licensing

Code in this repository is Apache-2.0 (see `LICENSE`), except the two Aave V4 deployment scripts in
`aave-v4/scripts/`, which are derivative works of Aave V4 and are distributed under Aave's Business Source
License for use in a test environment only (`aave-v4/scripts/LICENSE-BUSL-AAVE`). Mainnet data is public
chain data. Daily prices: data provided by CoinGecko.
