# "Zuchini" should find zucchini

One in nine searches in Recipe Box found nothing. Most of those weren't missing recipes. They were typos.

## What people type

We looked at 1,200 searches without a result, with nothing in them that says who typed them:

- 61% had a typo: "zuchini", "brocoli", "expresso"
- 22% used another word for the same thing: "coriander" for cilantro
- 17% were for recipes that we really don't have

## The small fix

We didn't add a search service. The app already knows about 900 ingredients. When a search finds nothing, it looks for the closest ingredient that's at most two letters away, and shows those recipes.

It says so, too: **"No results for zuchini. These are for zucchini."** The first version changed the word silently, and people thought that the search was broken.

## The result

Searches that find nothing went from 11% to 4%. For the other words, a list of 40 pairs was enough.

## What still goes wrong

Short words. "Oil" and "foil" are one letter apart. Below five letters, the app now allows one wrong letter instead of two.
