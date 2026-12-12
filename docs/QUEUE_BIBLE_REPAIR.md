# Repairing queued Bible passages

A queued passage retains its saved verses when its Bible is removed. It can still
play those verses, but Continuous cannot load surrounding verses from a missing
library. CRS marks an unresolved queue occurrence in red and italic with
**[Needs repair]**. Its hover notice identifies the unavailable Bible, book,
chapter, verse, or parallel/source text.

Selecting the occurrence opens the Bible editor and keeps its saved reference,
range, Opening Passage settings, and scene image choices. Available selector
values load normally. Unavailable values remain visible as **Unavailable: …**
with a red border; CRS does not silently substitute another Bible or book.

Choose an installed replacement Bible. CRS restores the saved book code and
range where the replacement contains them, using its local book name. If the
book or range is missing, choose valid values or edit the reference. The saved
queue occurrence remains unchanged until **Update Selected** succeeds. The row
and editor warning then clear if the updated passage resolves. Use **Update &
Take** to update live Output immediately; ordinary Update Selected keeps the
current Output unchanged.

Reinstalling the required Bible also clears the warning after the library
refresh. Guest Bible selection keeps its Host/Guest source key. A missing
parallel Bible remains unresolved until explicitly replaced or the display mode
is changed.

## Manual checks

1. Keep a queued passage after removing its Bible. Restart CRS and confirm the
   row warning remains, saved text can play, and selection loads the known data.
2. Select a replacement containing the same book/range. Confirm the editor fills
   it, the saved row stays marked until Update Selected, and updating clears it.
3. Try a replacement without that book, chapter, or verse. Confirm the saved value
   is visible with a red border and no different book is silently selected.
4. Switch to a healthy queue item and confirm the previous red borders clear.
5. Reinstall the removed Bible and confirm the row and editor recover on refresh.
6. After repairing and taking the occurrence live, check Continuous before/after
   the selected range and Preview/OBS/Presentation synchronization.
