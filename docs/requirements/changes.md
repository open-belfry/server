# Issues, proposals, versions (CHG)

How a community changes what it runs or does, and keeps a record of how it got there. Stated by
the owner on 2026-12-07. The philosophy behind it, in his words: "The idea is to learn from open
source software and embrace that for communities." A belfry is a community that develops
something together: Belfry is a community developing software, Open Source Village a community
developing a pop-up village with workshops. What open source learnt about issues, proposals,
branches, releases and change logs is offered to every community.

Nothing in this chapter is built unless a line says so; the contract will be `docs/changes.md`.

## Issues

- **CHG-1** [server] Every belfry has a public page `/issues` by default: the equivalent of
  GitHub issues, without ticketing. "Make a public website /issues as a default equivalent of
  opensourcevillage.org (without ticketing, more like a GitHub issues equivalent)" (owner,
  2026-12-07) Built 2026-12-15: every belfry gets a public channel `issues` with its page at
  `/issues` (followers.DEFAULTS; not made where another channel already has that page). The page
  looks like opensourcevillage.org/requests without its theme: title and "New issue" on top, one
  box with Open / Closed counts, rows with a state icon, title, "#n opened … by Name role" and
  the number of replies (owner, 2026-12-15: "a default /issues that looks a lot like
  opensourcevillage.org/requests but without the OSV theme").
- **CHG-1a** [server] A persona reports the problems it finds as issues on `/issues` (its tool
  `report_issue`, a root message in the issues channel); the page marks its author "test persona"
  (owner, 2026-12-15: "In the default prompt for personas, they should report their issues there").
- **CHG-2** [all] The page is only a web interface to let anyone post an issue in the `issues`
  channel; it replaces nothing. Members and agents keep working in the channel, and any agent
  is free to do what it wants with a new issue, such as turning it into a to-do. "Doesn't
  replace, it's just a web interface to let anyone post an issue in that channel. Any agent is
  free to do whatever they want to do such as turning new issues into todos." (owner,
  2026-12-07)
- **CHG-3** [server] Someone from outside posts as a guest (MOD-8): an account with a proven
  e-mail, never anonymously. (lead, 2026-12-07, to confirm) → docs/requests.md

- **CHG-4** [server] On the issues and proposals pages every named person shows with a small
  avatar that opens their profile. "Also show small avatars. Make them clickable to go to their
  profile." (owner, 2026-12-07, on the canvas) → boards issues/*, proposals/*
  Built 2026-12-21: for a person whose profile is `listed` or `public` (website-accounts.md),
  their picture when the belfry keeps it on its own Blossom, else the default drawn from their
  key, beside the name, both linking to `https://chat.<domain>/u/<username>` (webthreads
  `_faces`, `_person`); a `private` profile, a key with no account here, or an e-mail sender
  from outside is the name alone.
- **CHG-5** [all] Issues, proposals and their comments take tags (hashtags). A person writes a
  hashtag in the text, or adds or removes one through the interface; the interface does it by
  posting a reply that carries the change, so the timeline always shows who added or removed a
  tag and when. Lists show the tags and filter by them. "add support for tags (hashtags).
  People can simply manually add hashtags in the text of their issue / proposal or comment or
  via the interface which effectively behind the scene adds a new reply with the hashtag so
  there is always a timeline item who and when added or removed that hashtag." (owner,
  2026-12-07, on the canvas) → board issues/tags-laptop. A proposal's scope (CHG-11) is such
  tags, from the stewards' list.
- **CHG-6** [server] The thread of an issue or a proposal is a timeline: only comments are open
  by default; everything else (a to-do made, a tag added or removed, closed or reopened) is one
  line that can be expanded. The to-dos made from it are also listed on the right, open or
  done. "I'd keep the todos on the right but here in the timeline I'd just have a line item not
  a full [row] (but could be expanded). So that we have more a timeline view. Only the comments
  are expanded by default." (owner, 2026-12-07, on the canvas)
- **CHG-7** [server] [apps] Tags are chosen with one tags picker, the same wherever tags are set
  (new issue, editing tags, the guest form): the most recently used tags one tap away, typing
  autocompletes existing tags, and a new tag can be created. Hashtags written in the text are
  added as tags by themselves. "Add a tags picker component based on most recently used tags
  with ability to add new tags with autocomplete. Automatically add tags based on hashtags in
  the text if any." (owner, 2026-12-07, on the canvas) → board issues/new-member-laptop
- **CHG-8** [server] [apps] A change undone within a minute (a tag added then removed, closed
  then reopened) is hidden from the timeline by default, with one faint line to show it.
  "Make sure that changes undone within a minute are hidden by default to reduce noise."
  (owner, 2026-12-07, on the canvas) The events stay; only the display hides them.
- **CHG-9** [server] [apps] The header of an issue or a proposal shows who took part in the
  conversation so far and how many comments there are; a tap jumps there. The proposal and
  every comment can be collapsed and expanded, and the choice is remembered for that version:
  a new version of the proposal or an edit of a comment shows it expanded again. "The header
  should show who participated so far in the conversation and how many comments so that we can
  easily click on tap to jump right there. We should also be able to easily collapse the
  proposal or any comment and expand and remember that for a given version. So if new version
  or edit of a comment it goes back to default expanded." (owner, 2026-12-07, on the canvas)
  → board proposals/one-phone-dark. Remembered on the device (lead, to confirm).
  Built on the server 2026-12-21: the thread page's header names who took part and the
  comment count, linking to the comments; the proposal and every comment fold, and the page
  keeps each version's choice on the device, so a new version or an edit opens again
  (webthreads.py). The apps' own cards are theirs to change.

## Proposals

- **CHG-10** [server] Every belfry has a public page `/proposals`: the equivalent of pull
  requests. "a public /proposals as an equivalent to pull requests which should define the
  scope" (owner, 2026-12-07) Reading is public; proposing and voting stay with members (lead,
  to confirm).
- **CHG-11** [all] A proposal can state its scope as hashtags: "#website, #permissions, #roles,
  #apps, #ios #android, ..." (owner, 2026-12-07) The scope is always optional: nothing is
  required and nothing is said when it is empty. "Always optional. So no need to require
  anything or say anything." (owner, 2026-12-07, on the canvas) Stored as topic tags (`t`) on
  the proposal, the same tags as CHG-5.
- **CHG-12** [all] A proposal is decided by one steward by default; a proposal can change that
  rule. "Default is one steward but a proposal can change that." (owner, 2026-12-07)
- **CHG-13** [all] A proposal records the intention behind a change and, once it is carried
  out, the actual change, so the passed proposals are the record of how the community got
  there. "list the intention behind each change and the actual change. So that we keep a proper
  record of how we got there." (owner, 2026-12-07)
- **CHG-14** [team] For Belfry itself the record lives at openbelfry.org/proposals; each
  belfry's own `/proposals` is for its community's decisions. (owner, 2026-12-07: "Ok")
- **CHG-15** [team] The owner's requests become proposals only for big changes, written by the
  agent from his words; small changes ship as before. "for now only do it for big changes.
  Still need to optimize for speed at this stage." (owner, 2026-12-07)
- **CHG-19** [server] [apps] Proposals look and behave like issues (and like requests): the same
  rows, the same thread. Both lists have one line of filters only: first a dropdown chip for
  the state ("State: …"), then the tags. A proposal's states are Draft, Open, Passed, Closed
  (issues: Open, Closed); a proposal that was carried out stays Passed and shows what changed,
  a declined one is Closed; there is no separate "Done". "Proposals need to look quite similar
  to /issues or /requests. It's the fundamental same idea and needs to feel familiar. I'd have
  one line of filters only with first based on state (all, draft, open, passed, closed) then
  tags. So maybe the first chip is like a dropdown chip to show: state: $state." (owner,
  2026-12-07, on the canvas) → boards proposals/list-laptop, issues/list-laptop

## Learn at home first, then contribute back

- **CHG-16** [all] A community learns with itself first before something is released to other
  belfries, and what proved itself is contributed back to the core. This holds for every
  community, Belfry included. "we learn first with ourselves before releasing to other belfries
  (which btw goes for everyone, like the /requests app on osv tested in that community and now
  being ported to the core). So that's a general principal for all communities to contribute
  back to the core" (owner, 2026-12-07) Example: the requests pages were built and tried by
  Open Source Village on its own website, and become the core's `/issues` (CHG-1).
- **CHG-17** [team] The public docs have a section on how to contribute to Belfry, and CHG-16 is
  part of it. "We should btw have a section on how to contribute to openbelfry and this should
  be part of it." (owner, 2026-12-07)
- **CHG-18** [team] Versions and branches (CHG-20) are tried on Belfry itself, on
  openbelfry.org, before they are offered to communities. (owner, 2026-12-07, by CHG-16)

## Versions, branches, change log (under discussion)

- **CHG-20** [all] A community keeps versions and branches with a change log: branches to
  explore ideas on the side that may or may not become part of a release, and releases
  numbered x.y.z (big, minor, patch). "Maybe we should keep a versioning and branches
  structure with change log. Branches to explore ideas on the side that may or may not be part
  of a release, and the big/minor/patch release of x.y.z." (owner, 2026-12-07) (to confirm:
  what a version covers and who cuts a release)
