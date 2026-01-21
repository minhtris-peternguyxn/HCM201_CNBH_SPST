# Thanh Bảo Kiếm - How to Play

## Overview
A multiplayer political simulation game where players take on the role of government officials navigating ethical dilemmas while managing their reputation and avoiding "the furnace" (corruption investigation).

---

## Game Setup

### For Admin
1. Navigate to `/admin`
2. Login with admin credentials
3. Set room password (optional)
4. Click **"Mở Đăng Ký"** to allow players to join
5. Once all players joined, click **"Bắt Đầu Game"**

### For Players
1. Navigate to the main page `/`
2. Enter your name and room password (if required)
3. Wait in lobby until admin starts the game

---

## Gameplay

### Stats
| Stat | Vietnamese | Description |
|------|-----------|-------------|
| I | Liêm Chính | Integrity score |
| E | Kinh Tế | Economic score |
| T | Lòng Dân | Public trust score |
| H | Độ Nóng | Heat level (corruption risk) |

### Each Turn
1. Admin advances turn via "Force Next Turn"
2. A scenario appears with 2 options
3. Players choose an option
4. Stats are affected based on choices

### Inspection (Thanh Tra)
- Admin can trigger inspection (30% of players randomly selected)
- Only selected players see the countdown
- Results based on Heat level:
  - **H < 50**: Safe, may receive a random card
  - **H >= 50**: Warning, lose 50% of all stats
  - **H >= 80**: Eliminated (banned from game)

---

## Cards

| Card | Vietnamese | Effect |
|------|-----------|--------|
| Scanner | Thẻ Soi | View another player's stats |
| Denounce | Thẻ Tố Cáo | Force inspection on target player |
| Immunity | Kim Bài Miễn Tử | Block one inspection/denounce (auto-consumed) |

### Using Cards
- Click on a card in your inventory
- Scanner/Denounce: Select a target player
- Immunity: Automatically activates when needed

---

## Win Condition
- Game ends after the set number of turns (configurable by admin)
- Top 3 players by score are displayed
- Avoid getting "burned" (eliminated) before game ends!

---

## Tips
- Balance your stats - don't let any drop too low
- Keep Heat below 50 to avoid penalties
- Save Immunity card for critical moments
- Use Scanner to identify high-heat targets for Denounce
