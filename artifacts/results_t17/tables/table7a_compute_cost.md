# Table 7a: Per-Window Runtime, Token, Call, and Training Compute Accounting

Measured on `relay_test` (1,370 windows, seed 41) using 2x NVIDIA H100 NVL (96 GB). Full sealed test suite (`Slurm Job 1036`, 6,110 test windows + 1,800 E4 generations + E2 25%/50% masking) completed in `02:08:36` wall time (`4.29` GPU-hours).

| Method | Calls/Win | Median Prompt Tokens/Win | GPU Forward Time/Win (2x H100 NVL) | Pure Train GPU-h (1 seed) | Train+Cal GPU-h (1 seed) | Hardware / Notes |
|---|---|---|---|---|---|---|
| B1 Threshold Watchdog | 0 (rule) | 0 | <0.0001 s (CPU) | 0 | 0 | CPU deterministic rule |
| B2 Plain RF (43 feats, 1 seed) | 0 (tree) | 0 | <0.0005 s (CPU) | 0 (~2 s CPU) | 0 | scikit-learn RF on CPU |
| B2 Strong RF (220 feats, 20-seed) | 0 (tree) | 0 | ~0.008 s (CPU) | 0 (~35 s CPU) | 0 | 4,000 trees (20 seeds x 200) |
| B3 Single-Agent (Qwen3.5-9B LoRA) | 1.0 | 2209 | 0.151 s | 3.28 | 3.43 | bf16 LoRA, 1 full-context call/win |
| MA_R1 Multi-Agent (4x Qwen3.5-9B LoRA) | 4.0 | 2797 | 0.187 s | 4.39 | 4.78 | bf16 LoRA, 4 role-isolated calls + Cal_R logistic arbiter |
