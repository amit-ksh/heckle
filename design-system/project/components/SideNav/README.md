# SideNav

The app's left navigation: Logo, workspace switcher, grouped items (Test: Agents, Gauntlets, Hecklers; Results: Runs, Findings, Locked tests, Report cards) and Settings at the foot.

## Props
`groups` (`[{label, items: [{id, label, icon, count?}]}]`), `active` (item id), `workspace`.

## Rules
- The active item is an ink row with paper text; its count turns lime. One active item.
- 232px wide; collapse to the mark only below 960px.
