#!/usr/bin/env python3
"""
Texas Hold'em Poker Engine — Heads-Up Edition

This engine acts as the DEALER and REFEREE. It manages the deck, deals cards,
tracks betting, evaluates hands, and maintains hand history.

CRITICAL INFORMATION BOUNDARY:
- The AI (Claude) calls this script and sees ONLY what's printed to stdout.
- The player's hole cards are saved to a file the AI must NEVER read.
- The master game state (full deck, all cards) is saved to a file the AI must NEVER read.
- Community cards are revealed progressively, one street at a time.

Commands:
  new_game                    - Initialize a new game session
  new_hand                    - Shuffle and deal a new hand
  flop                        - Reveal the flop (3 community cards)
  turn                        - Reveal the turn card
  river                       - Reveal the river card
  bet <player|ai> <amount>    - Place a bet
  call <player|ai>            - Call the current bet
  raise <player|ai> <amount>  - Raise to a total amount
  check <player|ai>           - Check (no bet)
  fold <player|ai>            - Fold the hand
  allin <player|ai>           - Go all-in
  showdown                    - Evaluate hands and declare winner
  status                      - Print current game state (safe info only)
  hand_strength <cards> <community> - Evaluate a specific hand
  history                     - Print summary of all completed hands
  player_stats                - Print player's statistical profile
"""

import json
import os
import sys
import secrets
import tempfile
from pathlib import Path
from itertools import combinations
from collections import Counter
from datetime import datetime

# ============================================================
# CONFIGURATION
# ============================================================

STARTING_CHIPS = 1000
SMALL_BLIND = 10
BIG_BLIND = 20

# Game data directory — created relative to where the script is called from
GAME_DATA_DIR = Path("game_data")
MASTER_STATE_FILE = GAME_DATA_DIR / "master_state.json"  # AI MUST NEVER READ
AI_STATE_FILE = GAME_DATA_DIR / "ai_visible_state.json"  # AI can read this
HAND_HISTORY_DIR = GAME_DATA_DIR / "hand_history"
PLAYER_PROFILE_FILE = GAME_DATA_DIR / "player_profile.json"
SESSION_LOG_FILE = GAME_DATA_DIR / "session_log.json"

# Player cards directory — defaults to game_data/player_cards but can be overridden
# via --output-dir to save to the mounted workspace folder so computer:// links work.
# AI MUST NEVER READ any file in this directory.
PLAYER_CARDS_DIR = GAME_DATA_DIR / "player_cards"

# ============================================================
# CARD REPRESENTATION
# ============================================================

SUITS = ['h', 'd', 'c', 's']  # hearts, diamonds, clubs, spades
RANKS = ['2', '3', '4', '5', '6', '7', '8', '9', 'T', 'J', 'Q', 'K', 'A']
RANK_VALUES = {r: i for i, r in enumerate(RANKS)}

SUIT_SYMBOLS = {'h': '\u2665', 'd': '\u2666', 'c': '\u2663', 's': '\u2660'}
SUIT_NAMES = {'h': 'Hearts', 'd': 'Diamonds', 'c': 'Clubs', 's': 'Spades'}
RANK_NAMES = {
    '2': '2', '3': '3', '4': '4', '5': '5', '6': '6', '7': '7',
    '8': '8', '9': '9', 'T': '10', 'J': 'Jack', 'Q': 'Queen',
    'K': 'King', 'A': 'Ace'
}

HAND_RANKINGS = [
    "High Card", "One Pair", "Two Pair", "Three of a Kind",
    "Straight", "Flush", "Full House", "Four of a Kind",
    "Straight Flush", "Royal Flush"
]


def card_to_str(card):
    """Convert card like 'Ah' to 'A\u2665'"""
    rank, suit = card[0], card[1]
    return f"{RANK_NAMES[rank]}{SUIT_SYMBOLS[suit]}"


def card_to_pretty(card):
    """Convert card like 'Ah' to 'Ace of Hearts'"""
    rank, suit = card[0], card[1]
    return f"{RANK_NAMES[rank]} of {SUIT_NAMES[suit]}"


def create_deck():
    """Create and cryptographically shuffle a standard 52-card deck."""
    deck = [f"{r}{s}" for r in RANKS for s in SUITS]
    # Use secrets module for cryptographic randomness
    # Fisher-Yates shuffle with secure random
    for i in range(len(deck) - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        deck[i], deck[j] = deck[j], deck[i]
    return deck


# ============================================================
# HAND EVALUATION
# ============================================================

def evaluate_hand(cards):
    """
    Evaluate the best 5-card poker hand from a set of cards.
    Returns (hand_rank, tiebreaker_values, hand_name, best_5_cards)
    hand_rank: 0-9 (higher is better)
    """
    if len(cards) < 5:
        return (-1, [], "Incomplete", cards)

    best = None
    for combo in combinations(cards, 5):
        result = _evaluate_five(list(combo))
        if best is None or result[:2] > best[:2]:
            best = result
    return best


def _evaluate_five(cards):
    """Evaluate exactly 5 cards. Returns (rank, tiebreakers, name, cards)."""
    ranks = sorted([RANK_VALUES[c[0]] for c in cards], reverse=True)
    suits = [c[1] for c in cards]
    rank_counts = Counter(ranks)

    is_flush = len(set(suits)) == 1

    # Check for straight
    is_straight = False
    straight_high = -1
    unique_ranks = sorted(set(ranks), reverse=True)

    if len(unique_ranks) == 5:
        if unique_ranks[0] - unique_ranks[4] == 4:
            is_straight = True
            straight_high = unique_ranks[0]
        # Ace-low straight (A-2-3-4-5)
        elif unique_ranks == [12, 3, 2, 1, 0]:
            is_straight = True
            straight_high = 3  # 5 is the high card in A-2-3-4-5

    # Classify hand
    counts = sorted(rank_counts.values(), reverse=True)
    count_ranks = sorted(rank_counts.items(), key=lambda x: (x[1], x[0]), reverse=True)

    if is_straight and is_flush:
        if straight_high == 12:  # Ace-high straight flush
            return (9, [straight_high], "Royal Flush", cards)
        return (8, [straight_high], "Straight Flush", cards)
    elif counts == [4, 1]:
        quad_rank = count_ranks[0][0]
        kicker = count_ranks[1][0]
        return (7, [quad_rank, kicker], "Four of a Kind", cards)
    elif counts == [3, 2]:
        trip_rank = count_ranks[0][0]
        pair_rank = count_ranks[1][0]
        return (6, [trip_rank, pair_rank], "Full House", cards)
    elif is_flush:
        return (5, ranks, "Flush", cards)
    elif is_straight:
        return (4, [straight_high], "Straight", cards)
    elif counts == [3, 1, 1]:
        trip_rank = count_ranks[0][0]
        kickers = sorted([r for r in ranks if r != trip_rank], reverse=True)
        return (3, [trip_rank] + kickers, "Three of a Kind", cards)
    elif counts == [2, 2, 1]:
        pairs = sorted([r for r, c in rank_counts.items() if c == 2], reverse=True)
        kicker = [r for r, c in rank_counts.items() if c == 1][0]
        return (2, pairs + [kicker], "Two Pair", cards)
    elif counts == [2, 1, 1, 1]:
        pair_rank = [r for r, c in rank_counts.items() if c == 2][0]
        kickers = sorted([r for r in ranks if r != pair_rank], reverse=True)
        return (1, [pair_rank] + kickers, "One Pair", cards)
    else:
        return (0, ranks, "High Card", cards)


# ============================================================
# GAME STATE MANAGEMENT
# ============================================================

def _atomic_write_json(filepath, data):
    """Write JSON atomically: write to temp file, then rename.

    Prevents corrupted state files if the process is interrupted mid-write.
    """
    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=filepath.parent, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=2)
        os.replace(tmp_path, filepath)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def init_game_data():
    """Create game data directories."""
    GAME_DATA_DIR.mkdir(parents=True, exist_ok=True)
    HAND_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    PLAYER_CARDS_DIR.mkdir(parents=True, exist_ok=True)


def load_master_state():
    """Load the master state file."""
    if MASTER_STATE_FILE.exists():
        with open(MASTER_STATE_FILE) as f:
            return json.load(f)
    return None


def save_master_state(state):
    """Save the master state file (AI must NEVER read this)."""
    _atomic_write_json(MASTER_STATE_FILE, state)


def load_ai_state():
    """Load the AI-visible state file."""
    if AI_STATE_FILE.exists():
        with open(AI_STATE_FILE) as f:
            return json.load(f)
    return None


def save_ai_state(state):
    """Save state that the AI is allowed to see."""
    _atomic_write_json(AI_STATE_FILE, state)


def save_player_cards(cards, hand_number):
    """Save player's hole cards to a UNIQUE HTML file per hand.

    Uses a unique filename per hand (player_cards_hand_003.html) to prevent
    stale data from previous hands being displayed. This is critical because
    on some filesystems, overwriting existing files may fail silently.
    """
    PLAYER_CARDS_DIR.mkdir(parents=True, exist_ok=True)

    card_displays = []
    for card in cards:
        rank, suit = card[0], card[1]
        color = "#e74c3c" if suit in ['h', 'd'] else "#2c3e50"
        symbol = SUIT_SYMBOLS[suit]
        card_displays.append(f"""
        <div style="display:inline-block; width:120px; height:170px; border:3px solid #333;
                    border-radius:12px; margin:10px; background:white; position:relative;
                    box-shadow: 3px 3px 10px rgba(0,0,0,0.3); font-family: Georgia, serif;">
            <div style="position:absolute; top:10px; left:12px; font-size:28px; font-weight:bold; color:{color};">
                {RANK_NAMES[rank]}
            </div>
            <div style="position:absolute; top:50%; left:50%; transform:translate(-50%,-50%);
                        font-size:48px; color:{color};">
                {symbol}
            </div>
            <div style="position:absolute; bottom:10px; right:12px; font-size:28px; font-weight:bold;
                        color:{color}; transform:rotate(180deg);">
                {RANK_NAMES[rank]}
            </div>
        </div>""")

    html = f"""<!DOCTYPE html>
<html>
<head>
    <title>Your Hole Cards — Hand #{hand_number}</title>
    <meta charset="utf-8">
</head>
<body style="background:#1a6b3c; display:flex; justify-content:center; align-items:center;
             min-height:100vh; margin:0; flex-direction:column;">
    <h1 style="color:#f0e68c; font-family:Georgia,serif; text-shadow:2px 2px 4px rgba(0,0,0,0.5);
               margin-bottom:5px;">
        Your Hole Cards — Hand #{hand_number}
    </h1>
    <p style="color:#ccc; font-family:Georgia,serif; font-size:14px; margin-top:0;">
        DO NOT share these with Claude until the hand is over!
    </p>
    <div style="display:flex; justify-content:center;">
        {''.join(card_displays)}
    </div>
    <p style="color:#f0e68c; font-family:Georgia,serif; font-size:20px; margin-top:20px;">
        {card_to_pretty(cards[0])} &nbsp;&nbsp; {card_to_pretty(cards[1])}
    </p>
</body>
</html>"""

    filepath = PLAYER_CARDS_DIR / f"hand_{hand_number:03d}.html"
    with open(filepath, 'w') as f:
        f.write(html)

    # Verify the write succeeded by reading back
    with open(filepath, 'r') as f:
        content = f.read()

    card1_pretty = card_to_pretty(cards[0])
    card2_pretty = card_to_pretty(cards[1])
    if card1_pretty not in content or card2_pretty not in content:
        print(f"ERROR: Player card file verification failed! File may contain stale data.")
        sys.exit(1)

    # Return absolute path so computer:// links work correctly
    return filepath.resolve()


def get_hand_number():
    """Get the next hand number from session state, with file-count fallback."""
    ai_state = load_ai_state()
    if ai_state and "next_hand_number" in ai_state:
        return ai_state["next_hand_number"]
    # Fallback for sessions started before this field existed
    if not HAND_HISTORY_DIR.exists():
        return 1
    existing = list(HAND_HISTORY_DIR.glob("hand_*.json"))
    return len(existing) + 1


# ============================================================
# COMMANDS
# ============================================================

def cmd_new_game():
    """Initialize a fresh game session."""
    init_game_data()

    session = {
        "session_start": datetime.now().isoformat(),
        "starting_chips": STARTING_CHIPS,
        "blinds": [SMALL_BLIND, BIG_BLIND],
        "hands_played": 0,
        "next_hand_number": 1,
        "player_chips": STARTING_CHIPS,
        "ai_chips": STARTING_CHIPS,
    }
    save_ai_state(session)

    # Initialize player profile if it doesn't exist
    if not PLAYER_PROFILE_FILE.exists():
        profile = {
            "total_hands": 0,
            "vpip": 0, "vpip_opportunities": 0,
            "pfr": 0, "pfr_opportunities": 0,
            "hands_won": 0,
            "showdowns_reached": 0, "showdowns_won": 0,
            "total_bets": 0, "total_raises": 0, "total_calls": 0, "total_checks": 0, "total_folds": 0,
            "preflop_folds": 0,
            "cbet_opportunities": 0, "cbets_made": 0,
            "fold_to_raise": 0, "raise_faced": 0,
            "bluffs_caught": 0,
            "biggest_pot_won": 0,
            "biggest_pot_lost": 0,
            "chips_won_total": 0,
            "chips_lost_total": 0,
            "actions_by_street": {
                "preflop": {"bet": 0, "raise": 0, "call": 0, "check": 0, "fold": 0},
                "flop": {"bet": 0, "raise": 0, "call": 0, "check": 0, "fold": 0},
                "turn": {"bet": 0, "raise": 0, "call": 0, "check": 0, "fold": 0},
                "river": {"bet": 0, "raise": 0, "call": 0, "check": 0, "fold": 0},
            }
        }
        with open(PLAYER_PROFILE_FILE, 'w') as f:
            json.dump(profile, f, indent=2)

    print("=" * 50)
    print("  TEXAS HOLD'EM POKER — HEADS UP")
    print("=" * 50)
    print(f"  Starting chips: {STARTING_CHIPS} each")
    print(f"  Blinds: {SMALL_BLIND}/{BIG_BLIND}")
    print(f"  Player chips: {STARTING_CHIPS}")
    print(f"  AI chips: {STARTING_CHIPS}")
    print("=" * 50)
    print("  Ready to play! Use 'new_hand' to deal.")


def cmd_new_hand():
    """Shuffle deck, deal hole cards, post blinds."""
    init_game_data()
    ai_state = load_ai_state()
    if not ai_state:
        print("ERROR: No active game. Run 'new_game' first.")
        return

    hand_num = get_hand_number()
    deck = create_deck()

    # Deal: cards 0-1 to player, 2-3 to AI, 4-6 flop, 7 turn, 8 river
    player_cards = [deck[0], deck[1]]
    ai_cards = [deck[2], deck[3]]
    community = [deck[4], deck[5], deck[6], deck[7], deck[8]]

    # Determine dealer (alternates — odd hands: player is dealer/SB, even: AI is dealer/SB)
    player_is_dealer = (hand_num % 2 == 1)

    if player_is_dealer:
        sb_actor = "player"
        bb_actor = "ai"
    else:
        sb_actor = "ai"
        bb_actor = "player"

    player_chips = ai_state["player_chips"]
    ai_chips = ai_state["ai_chips"]

    # Post blinds
    if sb_actor == "player":
        player_chips -= SMALL_BLIND
        ai_chips -= BIG_BLIND
    else:
        ai_chips -= SMALL_BLIND
        player_chips -= BIG_BLIND

    pot = SMALL_BLIND + BIG_BLIND

    # Save MASTER state (AI must NEVER read this file)
    master = {
        "hand_number": hand_num,
        "deck": deck,
        "player_cards": player_cards,
        "ai_cards": ai_cards,
        "community_cards": community,
        "revealed_community": [],
        "current_street": "preflop",
        "pot": pot,
        "player_chips": player_chips,
        "ai_chips": ai_chips,
        "player_is_dealer": player_is_dealer,
        "current_bet": BIG_BLIND,
        "player_street_bet": SMALL_BLIND if sb_actor == "player" else BIG_BLIND,
        "ai_street_bet": SMALL_BLIND if sb_actor == "ai" else BIG_BLIND,
        "last_raise_increment": BIG_BLIND,  # For proper min-raise calculation
        "actions": [],
        "hand_complete": False,
        "who_acts_next": sb_actor,  # Pre-flop: SB/dealer acts first in heads-up
    }
    save_master_state(master)

    # Save player's cards to a UNIQUE file for this hand
    player_cards_file = save_player_cards(player_cards, hand_num)

    # Update AI visible state
    ai_state["current_hand"] = hand_num
    ai_state["next_hand_number"] = hand_num + 1
    ai_state["player_chips"] = player_chips
    ai_state["ai_chips"] = ai_chips
    save_ai_state(ai_state)

    # Print ONLY what the AI should see
    print("=" * 50)
    print(f"  HAND #{hand_num}")
    print("=" * 50)
    dealer_label = "Player" if player_is_dealer else "AI"
    print(f"  Dealer (Small Blind): {dealer_label}")
    bb_label = "AI" if player_is_dealer else "Player"
    print(f"  Big Blind: {bb_label}")
    print(f"  Blinds posted: {SMALL_BLIND}/{BIG_BLIND}")
    print(f"  Pot: {pot}")
    print("-" * 50)
    print(f"  AI hole cards: {card_to_str(ai_cards[0])}  {card_to_str(ai_cards[1])}")
    print(f"  AI hole cards (text): {card_to_pretty(ai_cards[0])}, {card_to_pretty(ai_cards[1])}")
    print("-" * 50)
    print(f"  Player chips: {player_chips}")
    print(f"  AI chips: {ai_chips}")
    print("-" * 50)
    first_to_act = "Player (Dealer/SB)" if player_is_dealer else "AI (Dealer/SB)"
    print(f"  Pre-flop action. First to act: {first_to_act}")
    print(f"  [Player's cards saved to: {player_cards_file}]")


def cmd_reveal_street(street):
    """Reveal community cards for the given street."""
    master = load_master_state()
    if not master:
        print("ERROR: No active hand.")
        return

    current = master["current_street"]

    expected = {"flop": "preflop", "turn": "flop", "river": "turn"}
    if current != expected.get(street):
        print(f"ERROR: Cannot reveal {street}. Current street is {current}.")
        return

    # Verify betting is complete before advancing to the next street
    player_all_in = master["player_chips"] == 0
    ai_all_in = master["ai_chips"] == 0
    bets_matched = master["player_street_bet"] == master["ai_street_bet"]

    if player_all_in or ai_all_in:
        pass  # No further betting possible when someone is all-in
    elif not bets_matched:
        print(f"ERROR: Cannot reveal {street}. Betting on {current} is not complete "
              f"(player bet: {master['player_street_bet']}, ai bet: {master['ai_street_bet']}).")
        return
    else:
        # Bets match, but verify both players have actually acted this street
        actions_on_street = [a for a in master.get("actions", []) if a["street"] == current]
        actors_acted = set(a["actor"] for a in actions_on_street)
        if len(actors_acted) < 2:
            print(f"ERROR: Cannot reveal {street}. Betting on {current} is not complete.")
            return

    community = master["community_cards"]
    revealed = master["revealed_community"]

    if street == "flop":
        new_cards = community[:3]
        revealed = new_cards
    elif street == "turn":
        new_cards = [community[3]]
        revealed = revealed + new_cards
    elif street == "river":
        new_cards = [community[4]]
        revealed = revealed + new_cards

    master["revealed_community"] = revealed
    master["current_street"] = street
    master["current_bet"] = 0
    master["player_street_bet"] = 0
    master["ai_street_bet"] = 0
    master["last_raise_increment"] = BIG_BLIND

    # Post-flop: non-dealer acts first in heads-up
    if master["player_is_dealer"]:
        master["who_acts_next"] = "ai"
    else:
        master["who_acts_next"] = "player"

    save_master_state(master)

    # Print revealed cards
    print("=" * 50)
    cards_str = "  ".join(card_to_str(c) for c in revealed)
    cards_text = ", ".join(card_to_pretty(c) for c in revealed)
    print(f"  {street.upper()}: {cards_str}")
    print(f"  Board: {cards_text}")
    print(f"  Pot: {master['pot']}")
    print(f"  Player chips: {master['player_chips']}")
    print(f"  AI chips: {master['ai_chips']}")

    first_label = "AI (BB)" if master["player_is_dealer"] else "Player (BB)"
    print(f"  First to act: {first_label}")
    print("=" * 50)


def cmd_action(actor, action, amount=0):
    """Process a betting action."""
    if actor not in ("player", "ai"):
        print(f"ERROR: Invalid actor '{actor}'. Must be 'player' or 'ai'.")
        return

    master = load_master_state()
    if not master:
        print("ERROR: No active hand.")
        return

    if master.get("hand_complete"):
        print("ERROR: Hand is already complete.")
        return

    # Enforce turn-to-act
    expected_actor = master.get("who_acts_next")
    if expected_actor and actor != expected_actor:
        print(f"ERROR: It is not {actor}'s turn. Expected: {expected_actor}.")
        return

    player_chips = master["player_chips"]
    ai_chips = master["ai_chips"]
    pot = master["pot"]
    current_bet = master["current_bet"]
    actor_street_bet = master[f"{actor}_street_bet"]
    other = "ai" if actor == "player" else "player"
    other_street_bet = master[f"{other}_street_bet"]
    actor_chips = player_chips if actor == "player" else ai_chips
    to_call = current_bet - actor_street_bet
    last_raise_increment = master.get("last_raise_increment", BIG_BLIND)

    action_record = {
        "street": master["current_street"],
        "actor": actor,
        "action": action,
        "amount": 0,
    }

    if action == "fold":
        action_record["amount"] = 0
        master["actions"].append(action_record)
        master["hand_complete"] = True
        winner = other
        save_master_state(master)

        # Resolve the hand
        _resolve_fold(master, winner)
        return

    elif action == "check":
        if to_call > 0:
            print(f"ERROR: Cannot check. Must call {to_call} or fold.")
            return
        action_record["amount"] = 0

    elif action == "call":
        if to_call <= 0:
            print(f"ERROR: Nothing to call. Use 'check'.")
            return
        call_amount = min(to_call, actor_chips)
        pot += call_amount
        actor_chips -= call_amount
        actor_street_bet += call_amount
        action_record["amount"] = call_amount
        # If caller is short (all-in), refund opponent's excess
        if actor_chips == 0 and actor_street_bet < other_street_bet:
            refund = other_street_bet - actor_street_bet
            pot -= refund
            other_street_bet = actor_street_bet
            if other == "player":
                player_chips += refund
                master["player_street_bet"] = other_street_bet
            else:
                ai_chips += refund
                master["ai_street_bet"] = other_street_bet

    elif action == "bet":
        if current_bet > 0:
            print(f"ERROR: There's already a bet. Use 'raise'.")
            return
        if amount < BIG_BLIND and amount < actor_chips:
            print(f"ERROR: Minimum bet is {BIG_BLIND}.")
            return
        bet_amount = min(amount, actor_chips)
        pot += bet_amount
        actor_chips -= bet_amount
        current_bet = actor_street_bet + bet_amount
        actor_street_bet += bet_amount
        master["last_raise_increment"] = bet_amount  # First bet sets the increment
        action_record["amount"] = bet_amount

    elif action == "raise":
        if to_call <= 0 and master["current_street"] != "preflop":
            print(f"ERROR: Nothing to raise. Use 'bet'.")
            return
        # Amount is the TOTAL raise-to amount
        raise_to = amount
        # Min-raise = current bet + last raise increment (proper poker rules)
        # e.g., bet 20 raised to 60 (increment 40) → min re-raise is 100 (60+40)
        min_raise = current_bet + last_raise_increment
        if raise_to < min_raise and raise_to < actor_chips + actor_street_bet:
            print(f"ERROR: Minimum raise to {min_raise}.")
            return
        additional = raise_to - actor_street_bet
        additional = min(additional, actor_chips)
        new_total = actor_street_bet + additional
        # Track the raise increment for future min-raise calculations
        master["last_raise_increment"] = new_total - current_bet
        pot += additional
        actor_chips -= additional
        current_bet = new_total
        actor_street_bet += additional
        action_record["amount"] = additional

    elif action == "allin":
        allin_amount = actor_chips
        pot += allin_amount
        actor_street_bet += allin_amount
        if actor_street_bet > current_bet:
            # All-in is a raise — update the increment
            master["last_raise_increment"] = actor_street_bet - current_bet
            current_bet = actor_street_bet
        elif actor_street_bet < other_street_bet:
            # All-in for less than opponent's bet — refund the excess to opponent
            refund = other_street_bet - actor_street_bet
            pot -= refund
            other_street_bet = actor_street_bet
            if other == "player":
                player_chips += refund
                master["player_street_bet"] = other_street_bet
            else:
                ai_chips += refund
                master["ai_street_bet"] = other_street_bet
        actor_chips = 0
        action_record["amount"] = allin_amount
        action_record["action"] = "allin"

    else:
        print(f"ERROR: Unknown action '{action}'.")
        return

    # Update chips
    if actor == "player":
        player_chips = actor_chips
        master["player_street_bet"] = actor_street_bet
    else:
        ai_chips = actor_chips
        master["ai_street_bet"] = actor_street_bet

    master["player_chips"] = player_chips
    master["ai_chips"] = ai_chips
    master["pot"] = pot
    master["current_bet"] = current_bet
    master["actions"].append(action_record)
    master["who_acts_next"] = other

    save_master_state(master)

    # Update AI visible state
    ai_state = load_ai_state()
    if ai_state:
        ai_state["player_chips"] = player_chips
        ai_state["ai_chips"] = ai_chips
        save_ai_state(ai_state)

    # Print result
    actor_label = "Player" if actor == "player" else "AI"
    if action == "check":
        print(f"  {actor_label} checks.")
    elif action == "call":
        print(f"  {actor_label} calls {action_record['amount']}.")
    elif action == "bet":
        print(f"  {actor_label} bets {action_record['amount']}.")
    elif action == "raise":
        print(f"  {actor_label} raises to {actor_street_bet}.")
    elif action == "allin":
        print(f"  {actor_label} goes ALL-IN for {action_record['amount']}!")

    print(f"  Pot: {pot} | Player: {player_chips} | AI: {ai_chips}")


def _resolve_fold(master, winner):
    """Resolve a hand that ended in a fold."""
    pot = master["pot"]
    winner_label = "Player" if winner == "player" else "AI"

    if winner == "player":
        master["player_chips"] += pot
    else:
        master["ai_chips"] += pot

    # Save hand history
    hand_record = {
        "hand_number": master["hand_number"],
        "blinds": [SMALL_BLIND, BIG_BLIND],
        "player_is_dealer": master["player_is_dealer"],
        "player_hole_cards": master["player_cards"],
        "ai_hole_cards": master["ai_cards"],
        "community_cards_revealed": master["revealed_community"],
        "actions": master["actions"],
        "result": {
            "type": "fold",
            "winner": winner,
            "pot": pot,
        },
        "ending_stacks": {
            "player": master["player_chips"],
            "ai": master["ai_chips"],
        }
    }

    hand_file = HAND_HISTORY_DIR / f"hand_{master['hand_number']:03d}.json"
    _atomic_write_json(hand_file, hand_record)

    # Update AI visible state
    ai_state = load_ai_state()
    if ai_state:
        ai_state["player_chips"] = master["player_chips"]
        ai_state["ai_chips"] = master["ai_chips"]
        ai_state["hands_played"] = ai_state.get("hands_played", 0) + 1
        save_ai_state(ai_state)

    save_master_state(master)

    # Update player profile
    _update_player_profile(hand_record)

    print("=" * 50)
    print(f"  {winner_label} wins {pot} chips (opponent folded)")
    print(f"  Player chips: {master['player_chips']}")
    print(f"  AI chips: {master['ai_chips']}")
    print("=" * 50)


def cmd_showdown():
    """Evaluate both hands and declare a winner."""
    master = load_master_state()
    if not master:
        print("ERROR: No active hand.")
        return

    if master.get("hand_complete"):
        print("ERROR: Hand is already complete.")
        return

    # Ensure all community cards are revealed
    revealed = master["revealed_community"]
    community = master["community_cards"]

    # Auto-reveal any remaining cards
    if len(revealed) < 5:
        revealed = community[:5]
        master["revealed_community"] = revealed
        master["current_street"] = "river"

    player_cards = master["player_cards"]
    ai_cards = master["ai_cards"]

    player_hand = evaluate_hand(player_cards + revealed)
    ai_hand = evaluate_hand(ai_cards + revealed)

    pot = master["pot"]

    # Determine winner
    if player_hand[:2] > ai_hand[:2]:
        winner = "player"
        winner_label = "Player"
    elif ai_hand[:2] > player_hand[:2]:
        winner = "ai"
        winner_label = "AI"
    else:
        winner = "tie"
        winner_label = "Tie"

    if winner == "player":
        master["player_chips"] += pot
    elif winner == "ai":
        master["ai_chips"] += pot
    else:
        # Tie: split pot. Extra chip goes to player closest to dealer's left
        # (in heads-up, that's the non-dealer / big blind)
        half = pot // 2
        remainder = pot - half * 2  # 0 or 1
        if master.get("player_is_dealer"):
            # AI is non-dealer (BB) — gets the extra chip
            master["player_chips"] += half
            master["ai_chips"] += half + remainder
        else:
            # Player is non-dealer (BB) — gets the extra chip
            master["player_chips"] += half + remainder
            master["ai_chips"] += half

    master["hand_complete"] = True

    # Save hand history
    hand_record = {
        "hand_number": master["hand_number"],
        "blinds": [SMALL_BLIND, BIG_BLIND],
        "player_is_dealer": master["player_is_dealer"],
        "player_hole_cards": player_cards,
        "ai_hole_cards": ai_cards,
        "community_cards": revealed,
        "actions": master["actions"],
        "result": {
            "type": "showdown",
            "winner": winner,
            "pot": pot,
            "player_hand": {"rank": player_hand[0], "name": player_hand[2],
                           "cards": [card_to_str(c) for c in player_cards]},
            "ai_hand": {"rank": ai_hand[0], "name": ai_hand[2],
                       "cards": [card_to_str(c) for c in ai_cards]},
        },
        "ending_stacks": {
            "player": master["player_chips"],
            "ai": master["ai_chips"],
        }
    }

    hand_file = HAND_HISTORY_DIR / f"hand_{master['hand_number']:03d}.json"
    _atomic_write_json(hand_file, hand_record)

    # Update AI visible state
    ai_state = load_ai_state()
    if ai_state:
        ai_state["player_chips"] = master["player_chips"]
        ai_state["ai_chips"] = master["ai_chips"]
        ai_state["hands_played"] = ai_state.get("hands_played", 0) + 1
        save_ai_state(ai_state)

    save_master_state(master)

    # Update player profile
    _update_player_profile(hand_record)

    # Print showdown results — NOW the AI can see everything
    print("=" * 50)
    print("  SHOWDOWN")
    print("=" * 50)
    board_str = "  ".join(card_to_str(c) for c in revealed)
    print(f"  Board: {board_str}")
    print("-" * 50)
    p_cards_str = f"{card_to_str(player_cards[0])}  {card_to_str(player_cards[1])}"
    a_cards_str = f"{card_to_str(ai_cards[0])}  {card_to_str(ai_cards[1])}"
    print(f"  Player: {p_cards_str}  —  {player_hand[2]}")
    print(f"  AI:     {a_cards_str}  —  {ai_hand[2]}")
    print("-" * 50)
    if winner == "tie":
        print(f"  SPLIT POT — {pot} chips divided equally")
    else:
        print(f"  {winner_label} wins {pot} chips with {player_hand[2] if winner == 'player' else ai_hand[2]}!")
    print(f"  Player chips: {master['player_chips']}")
    print(f"  AI chips: {master['ai_chips']}")
    print("=" * 50)


def _update_player_profile(hand_record):
    """Update the player's statistical profile based on a completed hand."""
    if not PLAYER_PROFILE_FILE.exists():
        return

    with open(PLAYER_PROFILE_FILE) as f:
        profile = json.load(f)

    profile["total_hands"] += 1
    actions = hand_record["actions"]

    # Track actions by street for each actor
    player_actions_by_street = {}
    ai_actions_by_street = {}
    player_raised_preflop = False
    preflop_last_raiser = None

    for action in actions:
        actor = action["actor"]
        street = action["street"]
        act = action["action"]

        # Track all actions by actor and street
        target = player_actions_by_street if actor == "player" else ai_actions_by_street
        if street not in target:
            target[street] = []
        target[street].append(act)

        # Track preflop last raiser (for c-bet detection)
        if street == "preflop" and act in ["raise", "allin"]:
            preflop_last_raiser = actor

        if actor == "player":
            # Global action counts — fixed: map action to profile key directly
            if act == "allin":
                profile["total_bets"] += 1
                profile["total_raises"] += 1
            else:
                key = f"total_{act}s"
                if key in profile:
                    profile[key] += 1

            # Track in street breakdown
            if street in profile["actions_by_street"]:
                act_key = act if act != "allin" else "raise"
                if act_key in profile["actions_by_street"][street]:
                    profile["actions_by_street"][street][act_key] += 1

            if street == "preflop" and act in ["raise", "allin"]:
                player_raised_preflop = True

    # VPIP: player voluntarily put money in pot (not just posting blind)
    profile["vpip_opportunities"] += 1
    preflop_acts = player_actions_by_street.get("preflop", [])
    if any(a in ["call", "raise", "allin"] for a in preflop_acts):
        profile["vpip"] += 1

    # PFR
    profile["pfr_opportunities"] += 1
    if player_raised_preflop:
        profile["pfr"] += 1

    # Preflop fold
    if preflop_acts and preflop_acts[-1] == "fold":
        profile["preflop_folds"] += 1

    # C-bet tracking: did the preflop aggressor bet the flop?
    flop_acts_player = player_actions_by_street.get("flop", [])
    flop_acts_ai = ai_actions_by_street.get("flop", [])
    if preflop_last_raiser == "player" and flop_acts_player:
        profile["cbet_opportunities"] = profile.get("cbet_opportunities", 0) + 1
        if flop_acts_player[0] in ["bet", "raise", "allin"]:
            profile["cbets_made"] = profile.get("cbets_made", 0) + 1

    # Fold-to-raise tracking: when player faces a raise and folds
    for street_name, street_actions_list in [("preflop", actions), ("flop", actions),
                                              ("turn", actions), ("river", actions)]:
        # Find sequences where AI raises/bets and player responds
        ai_raised = False
        for a in actions:
            if a["street"] != street_name:
                if ai_raised:
                    break
                continue
            if a["actor"] == "ai" and a["action"] in ["raise", "bet", "allin"]:
                ai_raised = True
            elif a["actor"] == "player" and ai_raised:
                profile["raise_faced"] = profile.get("raise_faced", 0) + 1
                if a["action"] == "fold":
                    profile["fold_to_raise"] = profile.get("fold_to_raise", 0) + 1
                ai_raised = False

    # Result tracking — compute net profit/loss instead of gross pot
    result = hand_record["result"]
    pot = result["pot"]

    # Calculate player's total investment in this hand
    blinds = hand_record.get("blinds", [SMALL_BLIND, BIG_BLIND])
    player_invested = blinds[0] if hand_record.get("player_is_dealer") else blinds[1]
    for a in actions:
        if a["actor"] == "player" and a["action"] != "fold":
            player_invested += a["amount"]

    if result["winner"] == "player":
        profile["hands_won"] += 1
        net_profit = pot - player_invested
        profile["chips_won_total"] += net_profit
        if pot > profile["biggest_pot_won"]:
            profile["biggest_pot_won"] = pot
    elif result["winner"] == "ai":
        profile["chips_lost_total"] += player_invested
        if pot > profile["biggest_pot_lost"]:
            profile["biggest_pot_lost"] = pot
    elif result["winner"] == "tie":
        # Tie: player gets back half the pot
        half = pot // 2
        net = half - player_invested
        if net >= 0:
            profile["chips_won_total"] += net
        else:
            profile["chips_lost_total"] += abs(net)

    if result["type"] == "showdown":
        profile["showdowns_reached"] += 1
        if result["winner"] == "player":
            profile["showdowns_won"] += 1

    _atomic_write_json(PLAYER_PROFILE_FILE, profile)


def cmd_status():
    """Print current game status (safe information only)."""
    master = load_master_state()
    ai_state = load_ai_state()

    if not master or not ai_state:
        print("No active game.")
        return

    print("=" * 50)
    print("  GAME STATUS")
    print("=" * 50)
    print(f"  Hand: #{master.get('hand_number', '?')}")
    print(f"  Street: {master.get('current_street', '?')}")
    print(f"  Pot: {master.get('pot', 0)}")
    print(f"  Current bet: {master.get('current_bet', 0)}")

    revealed = master.get("revealed_community", [])
    if revealed:
        board_str = "  ".join(card_to_str(c) for c in revealed)
        print(f"  Board: {board_str}")
    else:
        print("  Board: [no community cards yet]")

    print(f"  Player chips: {master.get('player_chips', 0)}")
    print(f"  AI chips: {master.get('ai_chips', 0)}")
    print(f"  Next to act: {master.get('who_acts_next', '?')}")
    print("=" * 50)


def _validate_card(card):
    """Return True if card is a valid 2-char string like 'Ah', 'Ts', '2d'."""
    if not isinstance(card, str) or len(card) != 2:
        return False
    return card[0] in RANK_VALUES and card[1] in SUIT_SYMBOLS


def cmd_hand_strength(cards_str, community_str=""):
    """Evaluate hand strength for given cards."""
    cards = cards_str.split(",")
    community = community_str.split(",") if community_str else []
    all_cards = cards + community

    for c in all_cards:
        if not _validate_card(c):
            print(f"ERROR: Invalid card '{c}'. Cards must be 2 characters: rank (2-9,T,J,Q,K,A) + suit (h,d,c,s). Example: Ah,Kd")
            return

    if len(all_cards) < 5:
        # Not enough for a full hand, show current best
        print(f"  Cards: {', '.join(card_to_str(c) for c in cards)}")
        if community:
            print(f"  Community: {', '.join(card_to_str(c) for c in community)}")
        print(f"  Need {5 - len(all_cards)} more cards for evaluation.")
        return

    result = evaluate_hand(all_cards)
    print(f"  Hand: {result[2]}")
    print(f"  Rank: {result[0]}/9")


def cmd_history():
    """Print summary of all completed hands."""
    if not HAND_HISTORY_DIR.exists():
        print("No hand history.")
        return

    files = sorted(HAND_HISTORY_DIR.glob("hand_*.json"))
    if not files:
        print("No hands played yet.")
        return

    print("=" * 50)
    print("  HAND HISTORY")
    print("=" * 50)

    for f in files:
        with open(f) as fp:
            h = json.load(fp)
        result = h["result"]
        winner = result["winner"].upper()
        pot = result["pot"]
        rtype = result["type"]

        if rtype == "showdown":
            p_hand = result.get("player_hand", {}).get("name", "?")
            a_hand = result.get("ai_hand", {}).get("name", "?")
            detail = f"Player: {p_hand} | AI: {a_hand}"
        else:
            detail = "fold"

        print(f"  Hand #{h['hand_number']}: {winner} wins {pot} ({detail})")

    print("=" * 50)


def cmd_player_stats():
    """Print player's statistical profile."""
    if not PLAYER_PROFILE_FILE.exists():
        print("No player profile yet.")
        return

    with open(PLAYER_PROFILE_FILE) as f:
        p = json.load(f)

    total = p["total_hands"]
    if total == 0:
        print("No hands played yet.")
        return

    vpip_pct = (p["vpip"] / p["vpip_opportunities"] * 100) if p["vpip_opportunities"] > 0 else 0
    pfr_pct = (p["pfr"] / p["pfr_opportunities"] * 100) if p["pfr_opportunities"] > 0 else 0
    win_pct = (p["hands_won"] / total * 100)
    sd_win = (p["showdowns_won"] / p["showdowns_reached"] * 100) if p["showdowns_reached"] > 0 else 0
    agg_actions = p["total_bets"] + p["total_raises"]
    agg_factor = (agg_actions / p["total_calls"]) if p["total_calls"] > 0 else agg_actions

    print("=" * 50)
    print("  PLAYER PROFILE")
    print("=" * 50)
    print(f"  Hands played: {total}")
    print(f"  Hands won: {p['hands_won']} ({win_pct:.1f}%)")
    print(f"  VPIP: {vpip_pct:.1f}%")
    print(f"  PFR: {pfr_pct:.1f}%")
    print(f"  Aggression Factor: {agg_factor:.2f}")
    print(f"  Showdowns: {p['showdowns_reached']} (won {sd_win:.1f}%)")
    print(f"  Preflop folds: {p['preflop_folds']}")
    print(f"  Biggest pot won: {p['biggest_pot_won']}")
    print(f"  Biggest pot lost: {p['biggest_pot_lost']}")
    print(f"  Net chips: {p['chips_won_total'] - p['chips_lost_total']:+d}")
    print("=" * 50)


# ============================================================
# MAIN
# ============================================================

def main():
    global PLAYER_CARDS_DIR

    if len(sys.argv) < 2:
        print(__doc__)
        return

    # Parse --output-dir flag (can appear anywhere in args)
    # This sets where player card HTML files are saved, so computer:// links work
    args = list(sys.argv[1:])
    output_dir = None
    filtered_args = []
    i = 0
    while i < len(args):
        if args[i] == "--output-dir" and i + 1 < len(args):
            output_dir = args[i + 1]
            i += 2
        else:
            filtered_args.append(args[i])
            i += 1

    if output_dir:
        PLAYER_CARDS_DIR = Path(output_dir) / "player_cards"
        PLAYER_CARDS_DIR.mkdir(parents=True, exist_ok=True)

    if not filtered_args:
        print(__doc__)
        return

    cmd = filtered_args[0].lower()

    if cmd == "new_game":
        cmd_new_game()
    elif cmd == "new_hand":
        cmd_new_hand()
    elif cmd in ("flop", "turn", "river"):
        cmd_reveal_street(cmd)
    elif cmd in ("bet", "call", "raise", "check", "fold", "allin"):
        if len(filtered_args) < 2:
            print(f"ERROR: Usage: {cmd} <player|ai> [amount]")
            return
        actor = filtered_args[1].lower()
        amount = int(filtered_args[2]) if len(filtered_args) > 2 else 0
        cmd_action(actor, cmd, amount)
    elif cmd == "showdown":
        cmd_showdown()
    elif cmd == "status":
        cmd_status()
    elif cmd == "hand_strength":
        cards = filtered_args[1] if len(filtered_args) > 1 else ""
        community = filtered_args[2] if len(filtered_args) > 2 else ""
        cmd_hand_strength(cards, community)
    elif cmd == "history":
        cmd_history()
    elif cmd == "player_stats":
        cmd_player_stats()
    else:
        print(f"ERROR: Unknown command '{cmd}'")
        print("Run without arguments to see usage.")


if __name__ == "__main__":
    main()
