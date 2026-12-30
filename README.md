# NRL Tracker for Home Assistant

![The score card and ladder card, with made-up players and results](images/preview.png)

Follow your NRL team in Home Assistant: live scores, key plays, match stats and the ladder, with two dashboard cards and events for your automations.

This is an unofficial fan project. See [About the data](#about-the-data) before you install it.

## What you get

- **A sensor for each team you follow**, with the current or next match, the whole round, plays, stats and the ladder.
- **11 competitions:** NRL, NRLW, men's and women's State of Origin, the Pre-Season Challenge, and men's and women's internationals, World Cups and Pacific Championships.
- **A score card** that shows your match, or the entire round.
- **A ladder card.**
- **Events** when either side scores, or the match starts, reaches a break or ends.
- **The right season.** It moves to the new draw by itself once the old season is over.
- Attributes that work with [ha-teamtracker](https://github.com/vasqued2/ha-teamtracker) cards.

## Install

You need Home Assistant 2026.3 or later.

1. Open the **Marketplace** in Home Assistant (called **HACS** before 2026.11).
2. Open the three-dot menu and choose **Custom repositories**.
3. Add `https://github.com/spicerackk/nrl-tracker-for-ha` as an **Integration**.
4. Find **NRL Tracker for Home Assistant**, download it, then restart Home Assistant.
5. Go to **Settings > Devices & services > Add integration** and search for **NRL Tracker**.
6. Choose a competition, then your team.

Add the integration again for each extra team or competition.

## Cards

The cards load by themselves. Edit a dashboard, choose **Add card**, and search for **NRL**. If you don't see them, refresh the browser.

**Updating from 1.0?** You can delete the two `/nrl_scores_frontend/` entries under **Settings > Dashboards > Resources**. They're no longer needed.

### NRL Score Card

Tap the card to see the key plays, tap again for match stats, and again to close them. The editor lets you choose what shows, how many plays to list, and whether to show the entire round.

```yaml
type: custom:nrl-score-card
entity: sensor.nrl_brisbane_broncos
```

### NRL Ladder Card

Pick any NRL Tracker sensor. The card shows the ladder for that sensor's competition, with your team highlighted. Origin and internationals don't have a ladder.

```yaml
type: custom:nrl-ladder-card
entity: sensor.nrl_brisbane_broncos
```

## The sensor

| State | Meaning |
| --- | --- |
| `PRE` | The next match hasn't started |
| `IN` | The match is on |
| `POST` | The match is over. The result stays for 24 hours after kick-off, then the next match shows |
| `NOT_FOUND` | nrl.com has no matches for this team |

The sensor updates every 30 seconds during a match, every minute around kick-off, and every 30 minutes the rest of the time.

## Automations

### Flash the lights when your team scores

`nrl_score_update` has `team`, `team_score`, `opponent_score`, `previous_team_score`, `previous_opponent_score`, `home_team`, `away_team`, `entity_id` and `scored_by`. `scored_by` is `team`, `opponent`, `both`, or empty when points are taken away.

```yaml
triggers:
  - trigger: event
    event_type: nrl_score_update
    event_data:
      team: "Brisbane Broncos"
      scored_by: team
actions:
  - action: light.turn_on
    target:
      entity_id: light.living_room
    data:
      flash: short
```

### Turn on the TV at kick-off

`nrl_match_state_change` has `team`, `entity_id`, `home_team`, `away_team`, `old_state` and `new_state` (`Pre`, `Live` or `Post`), and `old_period` and `new_period` (nrl.com's own names, such as `HalfTime`).

```yaml
triggers:
  - trigger: event
    event_type: nrl_match_state_change
    event_data:
      team: "Brisbane Broncos"
      old_state: Pre
      new_state: Live
actions:
  - action: media_player.turn_on
    target:
      entity_id: media_player.living_room_tv
```

`team` is the name you chose when you added the integration. Events usually arrive within a minute of the change showing on nrl.com.

## About the data

- Scores, plays, stats and badges come straight from [nrl.com](https://www.nrl.com) to your Home Assistant and browser. Nothing is sent anywhere else, and no account is needed.
- nrl.com doesn't offer this as an official service. It can change or stop without notice.
- [nrl.com's terms](https://www.nrl.com/terms-of-use) allow personal, non-commercial use. Use this at home, and don't republish what it shows.
- This project isn't affiliated with, endorsed by or sponsored by the National Rugby League or any club. Names, logos and badges belong to their owners.

## Problems

- **The sensor is unavailable:** nrl.com didn't answer. It tries again by itself.
- **The wrong team or no matches:** check the competition you chose. Some competitions aren't played every year.
- **Anything else:** [open an issue](https://github.com/spicerackk/nrl-tracker-for-ha/issues) with your Home Assistant version, your team and competition, and any `nrl_scores` lines from **Settings > System > Logs**.

## Development

The cards are plain web components in `custom_components/nrl_scores/frontend/`, with no build step. To run the tests with Python 3.14:

```sh
pip install -r requirements-test.txt ruff
ruff check .
pytest
```

## Licence

The code is under the [MIT licence](LICENSE). It doesn't cover nrl.com's data, names or logos.
