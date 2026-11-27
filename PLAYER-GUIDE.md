# Player Guide: GHOST VECTOR

Welcome to AstroSec Deep Space Recovery. Experimental relay satellite **GHOST-01** woke up after eleven years and is broadcasting corrupted telemetry. Your job is to recover all 8 signals and bring GHOST-01 home.

## Getting Started

1. Open `http://127.0.0.1:8080/board` and click **REGISTER**.
2. Choose a callsign (3-32 characters) and password (min 8 characters).
3. You can play **individually** or create/join a **Squadron (Team)** using an 8-character invite code on your Registration or Profile page.

## Mission Structure

- **Phase 1: Ghost Signal** (`G1 Power Loss`, `G2 Clock Drift`, `G3 Thermal Whisper`)
  - All three challenges are open from the start.
  - Download `ghost_telemetry.csv` directly from any Phase 1 challenge card.
  - Solving **G1 Power Loss** unlocks Phase 2.
- **Phase 2: Silent Vector** (`V1 SYNC`, `V2 VECTOR`, `V3 COORD`, `V4 PRIME`)
  - Download `vector_telemetry.csv` and `starmap.png`.
  - Marker codes look like `NAV_WORD_WORD_N` and can be submitted bare or wrapped as `AstroSec{NAV_...}`.
- **Final: HANDSHAKE.SYS** (`FINAL Bring It Home`)
  - Unlocks after solving all four Phase 2 challenges.
  - Open **HANDSHAKE.SYS** (`/handshake`), lock in all four marker codes, obtain/verify your master coordinate with the judge (or use `GV-PRACTICE-0001` in local practice mode), transmit the coordinate, and submit the revealed final flag on the Mission Board.

## Hints & Scoring

- Total possible score: **2,050 points**.
- Each of the first 7 challenges has 3 hints: Hint 1 is free, Hint 2 costs 10%, and Hint 3 costs 25%.
- Flags are case-insensitive.
- Check `/leaderboard` to see live rankings.
