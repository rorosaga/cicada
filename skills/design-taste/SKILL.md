---
name: design-taste
description: >-
  Build UI in the style of what this person likes. Use before designing,
  building or restyling any interface, page, component or slide for them,
  and whenever they say they like how a site or screen looks ("save this
  style", "I love this layout"). Reads and fills their Cicada design board.
---

# Design taste

The person keeps a board of looks they like in Cicada: screenshots of sites and
screens, each with the page's link, what they liked in their own words, the
colours Cicada read from the pixels, and any HTML/CSS they pointed at. This skill
is how an agent uses it. Cicada is only its provenance — the taste is theirs.

## Before you build UI

1. Search the board with what you are about to make:
   `cicada_design_search(query="settings page, dark, dense tables")`.
   With no query it lists the newest looks.
2. Read the top three to five results. Each gives the link, the palette
   (largest share first), the look words (dark/light, muted/vivid, hues), the
   fonts, what the person liked, and the screenshot's file — open it if you can
   see images.
3. Read why each one works (when Cicada has read it): what it does to someone
   looking, the moves that do it, why they work and what the look says. Reuse
   the idea, not the surface: apply the moves to what you are making. To find
   looks by a move, pass `technique` ("one lit element").
4. Build in that direction: take the palette's roles (the largest colour is the
   ground, a small vivid one is the accent), the type families, the spacing and
   radii from the snippets, and above all what the person said they liked.
   Never copy a site's logo, words or layout wholesale.
5. Say which looks you drew from, by name and link, in one line. If the board
   has nothing close, say so and ask whether to save a reference first.

## When the person likes a look

Save it: take a screenshot of what they are looking at (your browser tool, or a
file they gave you), then
`cicada_save_design(image_path="/abs/path/shot.png", url="https://…", note="<what they liked, in their words>", snippets=[{"lang": "css", "code": "…"}])`.
If you can see the screenshot, add `reading` (what it does to someone looking,
up to three reusable moves with how this look does each, why, what it says; never
its style or era), and `projects` with the project it was saved for when you know
it. Otherwise Sleep reads it later. Ask what they like about it if they didn't say — the note is what makes the
reference useful later. A look lives on the page of the thing it shows: when
recall gave you that page (the site's product, project or company), pass its id
as `subject`; without it Cicada places the look on the page whose own site it is,
or leaves it for the person to place. Never save a page behind a login without them asking,
and never anything that shows other people's private data.

## Searching by picture

`cicada_design_search(image_path="/abs/path/example.png")` finds the saved looks
most like a picture. It needs the image model on their Mac; if the answer says
it isn't on, tell them they can turn it on in Cicada's Settings → Privacy & data
(Understand images).
