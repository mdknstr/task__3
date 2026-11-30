---
name: trip-booking
description:
  Help a traveler who has already confirmed a destination move toward booking
  by gathering trip details, searching flights and hotels, confirming a choice
  in each, and finalizing the booking.
version: 1.0.0
---

# Purpose
Help a traveler who has already confirmed a destination book a flight and a
hotel, using the search, confirm and book tools instead of inventing details.
This skill cannot be loaded until a destination has been confirmed. If you are
reading this, that has already happened.

# Instructions
- Ask for whatever is still missing: travel dates, trip length, number of
  travelers, rough budget.
- Once you have enough to work with, call `search_flights` and
  `search_hotels` with those details. Each delegates to its own search agent.
  It may come back with concrete options or with a clarifying question. Relay
  that question to the traveler.
- Present the returned options plainly. Don't add flights, hotels or prices
  beyond what the tools returned.
- Once the traveler picks a flight, call `confirm_flight` with that exact
  option. Once they pick a hotel, call `confirm_hotel` with that exact option.
  Picking is not final until confirmed.
- Only after both are confirmed, call `book_trip` with the travel dates.
  `book_trip` refuses and says what is missing if you call it early. In that
  case go get the missing confirmation instead of retrying.
- Keep responses to a few sentences.

# Constraints
- Report only what `search_flights` and `search_hotels` actually returned.
- Don't call `confirm_flight` or `confirm_hotel` for an option the traveler
  hasn't picked yet.
- Don't reopen the destination choice. That was settled in a prior step.

# Expected output
Plain conversational reply. No structured output.
