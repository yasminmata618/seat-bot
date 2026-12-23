# GMU Seat Bot

Sends a phone alert when a seat opens in a full online class at George Mason University.

## Why I made it

Good online sections fill up fast, and the app many students use only let us track one class. I wanted something that could watch several classes at once and keep running without a laptop left on.

## How it works

1. GitHub Actions is scheduled to run the bot every 5 minutes (GitHub sometimes runs it late).
2. It checks GMU's public class search for each class on the list.
3. It compares what it sees with the last check.
4. If a seat or waitlist spot opened, it sends a phone alert with the course number (CRN) to register with.

It only sends alerts. It doesn't log in or register for anyone.

## Details I care about

- **No false hope:** if a seat opens but people are on the waitlist, they usually get it first, so the bot doesn't call it open.
- **No repeat alerts:** it remembers the last status, so one opening means one alert.
- **No lost alerts:** if an alert fails to send, it tries again on the next check.
- **Labs and lectures:** when two parts must be added together, the alert lists the other part too.
- **It tells me when it breaks:** after 3 checks in a row with problems, it sends a warning.
- **It knows when to stop:** it quits checking after the deadline to add classes.

## Built with

Python, GitHub Actions, and [ntfy](https://ntfy.sh) for phone alerts

## Use it yourself

1. Fork this repo.
2. Install the ntfy app and subscribe to a topic name that's hard to guess.
3. In your fork, go to **Settings > Secrets and variables > Actions** and add that name as a secret called `NTFY_TOPIC`.
4. Edit the term, classes and stop date at the top of `gmu_seat_bot.py`.
5. On the **Actions** tab, turn on workflows, open **GMU seat bot** and choose **Run workflow**. You should get a test alert.

## What's next

- Let each person keep their own class list without editing code
- Add tests for the alert rules

This is a personal project and isn't affiliated with George Mason University.
