# poker-with-ai

A Claude Code skill that lets you play heads-up Texas Hold'em against AI -- with real-time coaching, opponent profiling, and post-hand analysis to improve your game.

## How It Works

You play poker against Claude. Claude acts as both your **opponent** and your **coach**:

- **During the hand** -- Claude plays strategically: bluffs, value bets, reads your patterns. No hints, no tells. Just like a real opponent.
- **After the hand** -- Claude switches to coach mode: reveals its cards, walks through its reasoning, analyzes your decisions, and teaches concepts like pot odds, position, and bet sizing.

A Python engine acts as the dealer and referee, enforcing an **information boundary** -- Claude never sees your hole cards, just like a real game.

## Architecture

```
poker-with-ai/
  texas-holdem-poker/
    SKILL.md                    # Claude's instructions (gameplay, teaching, info boundary)
    scripts/
      poker_engine.py           # Python CLI: deck, betting, hand eval, state management
    references/
      strategy_guide.md         # Pre-flop ranges, post-flop concepts, exploitative play
  texas-holdem-poker.skill      # Packaged skill archive for distribution
```

### Information Boundary

The engine manages what Claude can and cannot see:

| File | Claude Can Read? | Purpose |
|------|:---:|---------|
| `master_state.json` | No | Full deck, player's cards, unrevealed community cards |
| `player_cards/` | No | HTML files showing player's hole cards |
| `ai_visible_state.json` | Yes | Chip counts, session info |
| `player_profile.json` | Yes | Aggregate stats on player tendencies |

This ensures Claude's decisions are never tainted by hidden information.

### Engine Commands

| Command | What It Does |
|---------|-------------|
| `new_game` | Start a fresh session (1000 chips, 10/20 blinds) |
| `new_hand` | Shuffle, deal, post blinds |
| `flop` / `turn` / `river` | Reveal community cards (one street at a time) |
| `bet` / `call` / `raise` / `check` / `fold` / `allin` | Betting actions |
| `showdown` | Evaluate both hands, declare winner |
| `status` | Current game state |
| `player_stats` | Your VPIP, PFR, aggression factor, and more |
| `history` | Summary of all completed hands |

### Player Profiling

The engine tracks your tendencies across hands:

- **VPIP** -- Voluntarily Put money In Pot (how loose/tight you play)
- **PFR** -- Pre-Flop Raise percentage
- **Aggression Factor** -- (bets + raises) / calls
- **C-bet frequency** -- How often you follow up pre-flop raises with flop bets
- **Fold to raise** -- How often you fold when facing aggression
- **Showdown win rate** -- How often you win at showdown

Claude uses these stats to adjust its strategy and give you targeted feedback.

## Features

- Cryptographically shuffled deck (Fisher-Yates with `secrets` module)
- Proper poker rules: min-raise tracking, side pot handling, turn-to-act enforcement
- Street transition validation (can't skip betting rounds)
- Atomic file writes (crash-safe state persistence)
- Per-hand HTML card display with visual card rendering
- Persistent hand history and player profile across sessions
- Post-hand teaching with street-by-street analysis
- Pattern spotting every 5-10 hands
- Session reviews with style classification and actionable advice

## Getting Started

### As a Claude Code Skill

Place the `texas-holdem-poker/` directory in your Claude Code skills path, or use the packaged `texas-holdem-poker.skill` file.

Then just tell Claude: **"Let's play poker"**

### Standalone Engine

```bash
python3 texas-holdem-poker/scripts/poker_engine.py new_game
python3 texas-holdem-poker/scripts/poker_engine.py new_hand
python3 texas-holdem-poker/scripts/poker_engine.py raise player 50
python3 texas-holdem-poker/scripts/poker_engine.py call ai
python3 texas-holdem-poker/scripts/poker_engine.py flop
# ... continue playing
```

## License

MIT
