# Changelog

Newest first. Each section is the release's notes, published verbatim. These
are the releases of the apps; what changed in the reading itself is in
`NOTES.md`.

## 0.9.3

- What the app keeps on the device is kept twice. If the system empties the app's storage, as an Android tablet did once, the library, set lists, markings and edits not sent yet come back from the app's own files, also with no network.
- An edit is safe on the device the moment you see it. Before, one made less than a second before the app was killed or the battery died could be lost. The same now holds for a change to a set list and for the viewer's settings.
- The app starts with your library even where its storage has trouble, and Settings says so. "Try again" on the start screen now looks for the copy on the device again too.
- Edits sent just before the app was killed are no longer sent a second time.
- After a bar is put in or taken out, markings, doubts and remarks stay on their own bars, and a new one is stored on the bar you put it on. Before, those behind that bar could be shown and stored a bar or two off, also after the piece was opened again.
- What you draw or type on a page is kept also when another device's edit arrives at that very moment. Before, a word being typed could be lost.
- Markings stay on the page right after an edit, also with no network. Before, they could be gone for some seconds until the server had answered.
- When the server's reader loses its graphics card it says so, gives the piece back and restarts to get the card again. The top bar shows "No graphics card" or "Fast reader away" until it is back.
- The server has to be updated to this release too.

## 0.9.2

- Pages turn as fast as you can press, at full sharpness: a page is never shown blurred first. In the apps every piece is made ready on the device ahead, about two minutes after this update.
- A piece just read, or never opened on the device, can still take a moment for each page when it is flicked through the instant it opens.
- A set list opens on its first piece at once, however long it is, and turning on from one piece to the next is as quick as inside a piece.
- Turning pages straight after an edit shows them at once. The pages the edit did not touch are no longer drawn again.
- Play uses less memory, and lets go of it again once you stop turning.
- Opening a piece from another piece's Play keeps the whole screen; the status bar came back before.
- Pages come back by themselves if the system takes the graphics memory from the app in the background, instead of staying white.
- The offline copy no longer stops at a piece whose reading cannot be drawn, and pages are fetched before sounds.
- New sounds: the udu's four strokes, and the piccolo snare with its snares off.
- The server has to be updated to this release too.

## 0.9.1

- Much faster, above all on a tablet. The library, set lists and pieces open from the device's own copy at once, and what is new on the server is fetched behind them.
- Pages of the open piece are made ready ahead, so quick page turns show the music far more often than an empty page.
- An edit is drawn as you make it: a note written, moved or deleted, undo and redo no longer wait for the page to be engraved again.
- The library scrolls without empty rows however fast you flick, and every row has the same height. Where the original prints another title, the row says so and you choose the title in the unfolded row.
- Buttons, lists and pages answer as the finger lands.
- Every dropdown has the app's own look, in both themes.
- Android: asking for a MIDI keyboard no longer freezes and closes the app, and Edit opens again afterwards.
- The server has to be updated to this release too.

## 0.9.0

- Many more instruments, in new groups: Mallets and Keyboards each have their own. Six grand and upright pianos, a honky-tonk, a Rhodes and a Pianet, six harpsichords and more organ stops. Solo violin, viola, cello and double bass, electric, archtop and bass guitar, banjo and ukulele. Bass trombone, muted and second trumpets, trombone falls, more tubas. Alto and bass flute, Eb clarinet, soprano saxophone, recorders. Concert, deep and piccolo snares, a 40-inch bass drum, a tam-tam, six pairs of crash cymbals, triangles, log drums, hand bells, a toy glockenspiel, and four whole drum kits, one of them with brushes.
- Trumpet, horn, trombone, tuba, flute, oboe, clarinet, bassoon, saxophones and piccolo now have a recording on every note, most at three strengths. The steel pan, xylophones, guitar, celesta and tubular bells are new recordings too.
- Every sound is the original recording, lossless and in stereo where it was recorded so. A device downloads what it plays the first time and keeps it; Settings can download whole groups, or everything, ahead, and keeps them up to date.
- Repeated notes take a recording at random instead of in turn, and every recording that took turns with another instrument or stroke is now an instrument of its own.
- While a sound downloads, Play and the keys show "Downloading" with its progress, and never play another sound in its place.
- A cornet, flugelhorn, tenor horn, baritone, euphonium, cor anglais and other instruments with no recording of their own say which instrument plays them.
- Loud passages with many instruments no longer clip: playback, the keys and the metronome share one volume and one limiter. The server has to be updated to this release too.

## 0.8.1

- An Instruments tab: every sound the app has, played from the keys on the screen, a computer's keys or a MIDI keyboard, with a metronome. A keyboard's knobs and pedals can be given what they do, and many keyboards are known by name.
- A Komplete Kontrol M32 works without Native Instruments' software: its buttons, 4-D encoder, lights and screen choose the instrument, the octave and the metronome in Instruments, and record, play, undo and move through the music in Edit. Any button can be given another job. Connect it in Settings, under Keyboard, in Chrome, Edge or the desktop app.
- Play along in Play: the piano button puts the keys under the music, sounding as the part's instrument and changing where the part does. Play free, or with the piece's playback.
- Keys play the note as written in the part (a glockenspiel's written C sounds two octaves up), and the M32's 4-D encoder sets the volume of everything the app plays.
- Edit takes notes from a MIDI keyboard, a key at a time, or records a take to a click or following your playing. Bars that were a close call are listed to check.
- Bring in sample libraries you own (SFZ, SoundFont, Decent Sampler, or a folder of WAV files) and make variants of any instrument. They are kept on your server and reach your other devices. What is played can also go out over MIDI to another program.
- More recorded sounds: organ, harpsichord, celesta, accordion, guitar, violas, string pizzicato and tremolo, muted trumpet and horn, piccolo, bass clarinet, alto and baritone saxophone, mallet rolls and more, and wider ranges for glockenspiel, crotales, marimba, xylophone, horn, trombone and violins. Neighbouring keys now sound alike, each mallet is its own instrument, and fast repeats no longer build up hiss.
- Save as PDF, as in Play: the pages as Play shows them, with your paper, markings and highlighter, from More in Play or from the library.
- The library shows each piece's current version, with its history a press away, and keeps your search when you come back from a piece.
- The server keeps a copy of its database every six hours and before each update. The server has to be updated to this release too.

## 0.8.0

- Tagged but never published (its Linux builds failed); everything in it is in 0.8.1.

## 0.7.16

- A sign over bars that are written out is drawn as the sign also where the bars it repeats stand under another sign. It was written as words ("Repeat the last 4 bars") over the notes.

## 0.7.15

- A sign over bars whose bars before stand under another repeat sign plays and writes out those bars. The bars were copied as the file holds them under a sign, empty, so the first bars came out empty, and taking the sign off left them empty.

## 0.7.14

- A sign that repeats any number of bars is drawn as the sign, with one slash between its dots for each bar it repeats and the number over it. Only two and four bars were signs; three, five or more were written as words.

## 0.7.13

- A sign that repeats several bars, put straight after another such sign, is drawn as a sign. It was written as words ("Repeat the last 4 bars") over empty bars, as at bars 292-295 of one part.

## 0.7.12

- A line no longer begins inside a sign that repeats several bars: the sign's bars are kept on one line and the sign is drawn over them. A four-bar sign whose bars came on two lines was written as words cut off at the page's edge. A line break set by hand inside such a sign is refused.
- A clef that changes nothing for the player is no longer drawn: one over bars that are only rests, one inside a multi-bar rest, or the same clef again. A part made from another player's kept that player's clefs over bars that are now rests, and the clef after them was drawn as a change.
- Edit, Bars, Repeat can put one sign over several selected bars that repeats as many bars before them, and the one-bar sign works again in a part that already has a sign over several bars.

## 0.7.11

- After a paste, or a multi-bar rest written as single bars or opened, the editor lays the lines of the piece out again as Play shows them. Bars pasted over a rest were all squeezed onto the line the rest had stood on.
- Edit, Bars, Lines and pages has "Lay out the lines again" for everything else that crowds a line, such as many notes written into one bar. It changes no note, and Undo takes it back.

## 0.7.10

- A bar that only rests is drawn as wide as the rests beside it when a text, such as a tempo, was placed partway into it. It was drawn very narrow, as bar 188 of one part was after its notes were made a rest.

## 0.7.9

- Taking out a line or page break in Edit drew the bars that moved up on both pages. They are now on the page that holds them, and Edit shows that page. The piece itself was never changed.

## 0.7.8

- In Edit, a text with a dashed line after it, such as "poco accel." or "molto rall.", can be pressed and is selected, also on its dashes. Taking it out takes its line with it, "Line…" moves where the line ends or takes only the line out, and "Add a line…" draws one after any text.
- In Edit, a selected bar lists what is written over and under it: texts, a line begun in an earlier bar, dynamics, hairpins, octave and pedal lines, chord symbols, segno and coda. Press one to select it; W and Shift+W step through them.
- In Edit, pressing a bar under a tempo with a metronome mark selects the bar, not the tempo.
- Bars kept on the line before (Shift+Enter) at the top of a page were drawn on both pages in Edit. Fixed; the piece itself was never changed.
- Joining empty bars into a multi-bar rest splits it where a printed part does: at a change of time, key or clef, after a double or final barline, at repeats, endings, rehearsal marks, tempo and other text.
- The server has to be updated to this release too.

## 0.7.7

- In Edit, the clef list shows each clef's sign beside its name, the octave clefs with their 8. Where the browser cannot draw in a list (Firefox, the Linux app), the names alone.

## 0.7.6

- A note left to ring on (a tie with no next note) is drawn as an arc to the end of its bar, or up to the next note, instead of a small cap over the note.
- Notes you write or edit are beamed as engravers do: over a rest within a beat, and across triplets one after another up to the middle of the bar. A triplet under one beam of its own has no bracket; otherwise it has one.
- New in Edit, Notes: join the selected notes under one beam or take them out of it (J, Shift+J), and show or hide a triplet's bracket (K, Shift+K).
- Setting a clef replaces the clef at that point, also one left at the end of the line before, and setting the clef already in force adds nothing.
- Joining empty bars into a multi-bar rest no longer squeezes several lines into one.
- New in Edit, Bars: begin a new line or a new page at a bar (Enter, Ctrl+Enter), or keep the selected bars on the line before (Shift+Enter). Ten bars of rest across a page turn can now go on either page.
- The server has to be updated to this release too.

## 0.7.5

- In Play and Check, some pages stayed white with only the doubt boxes showing, while Edit showed them as they should be. This came in with 0.7.4 and hit pages with a bold tempo marking such as "Allegro". Fixed: those pages are drawn again, and a page that cannot be drawn in the background is now always drawn the old way instead of being left blank.
- More pages are drawn in the background, also those with dashed lines or chord names.
- In Microsoft Edge, opening some pieces could close the whole tab: those with a tempo marking that shows a note, such as "♩ = 54". Fixed, and should any page ever close the tab while it is drawn, that browser draws pages the old way from then on.
- "Correct from reading 2" no longer marks the doubt whose reading was put in as handled. The bar's doubts stay to fix until you press Done.
- Undoing "Correct from reading 2" puts the bar back fully: it no longer counts as corrected, "Correct from reading" is offered again, and the doubt you were on stays selected.
- The server has to be updated to this release too.

## 0.7.4

- The library opens much faster on a tablet: on the test tablet all pieces were in the list after about 1.7 seconds, against 5.5.
- The device's offline copy no longer asks the server about every piece each time the app starts.
- Pieces open faster, and a piece that opens on its original no longer waits for its reading to be drawn.
- Turning pages is smoother: the pages are drawn as pictures in the background, and the first turn after opening a piece no longer shows a white page.
- After writing a note the page is updated faster, also when the note changes where the lines break, and after an undo.
- Saving while editing does much less work on the device.
- A note written while the piece was being saved could be written twice. Fixed.
- The server answers while it draws pages, so the app stays quick while the server redraws, and a reading it cannot draw is refused at once instead of being tried again on every open.
- The server has to be updated to this release too.

## 0.7.3

- A doubt about a bar the two readings have differently is a choice between them on every piece, also on pieces read before 0.7.2.
- With the side bar dragged wide beside the music, the original stays above the readings and the readings stand side by side under it.
- The server has to be updated to this release too.

## 0.7.2

- In Check, the original is always shown first and the readings under it, side by side. On a tablet held upright the original stands to their left, so every answer is in sight.
- Where the two readings of a bar differ, a doubt about that bar is a choice between them, not a yes or no.
- A page the reading could not read is shown in the side bar, so it can be answered without going to it.
- A bar of the reading is shown on paper the size of the bar, without white space beside it.
- "Reading is wrong" stays on the doubt. "Correct it now", or "Correct from reading 1" or "2", opens the editor on that bar, and "Done, it matches" marks it corrected and goes on to the next doubt. The "Correct" switch is gone.
- A bar you corrected is green, with a small mark in its corner.
- To select several bars on a touch screen, tap the first and press and hold the last. "Up to…" is gone.
- Triangle and square noteheads are drawn as their shapes, and a circled cross is as wide as a normal notehead.
- The server has to be updated to this release too.

## 0.7.1

- The library opens faster: the first screenful of pieces is drawn at once and the rest while the device is idle.
- Switching a piece to writing no longer redraws the whole page, which was slow on a tablet.
- Scans and photos read better. On pieces made into scanned pictures and checked against the original, about 15% more bars now come out as printed. The measurements are in `NOTES.md`.
- On a scan, line breaks are found from where the bars stand, so the page's bar numbers and rest counts can be used on more pages.
- Rest counts are read on scans, hand-written ones included, and a rest the reading ran into the next bar is cut off and given its printed count.
- One-bar repeat signs are found in the page's own ink, a one-bar sign with a number over it is no longer taken for a two-bar sign, and changes of time are read on more scans.
- Notes and rests the first engine missed in a one-voice bar are filled in from its second reading.
- The server has to be updated to this release too.

## 0.7.0

- A piece is one screen. Play and Edit are one view with a switch to write, and the doubts and the proofreading are one Check view: the bar you picked at the top of the side bar, the doubts under it, the original or the reading a press away.
- In Check you can mark several bars at once, as in Edit, and answer them together. Every doubt opens on its bar, zoomed, and none leads nowhere.
- A piece can be copied, with or without its markings.
- A piece keeps its file's name as its title until you choose another, and "Keep this title" stops a reading offering one. The part's name has a field of its own, and the original file's name is out of the way.
- Pieces and set lists are sorted by title to begin with. Pieces the app makes to measure itself are not in the library.
- The library opens much faster, and at once when you come back to it.
- Libraries from other apps can be imported, set lists included.
- A white correction pen takes the colour of the paper in the reading.
- In Play a pen set on the page draws straight away, and a finger still turns, scrolls and pinches.
- Pinch, Ctrl and the wheel, or Ctrl and plus and minus make the piece larger or smaller, never the whole app, and a page held closer stays sharp.
- Playback speed can be anything from 10 to 400 a minute.
- A multi-bar rest is drawn as one bar with its number unless you choose the rest signs, for everything, a set list or a piece.
- The settings are in tabs, grouped most used first, and each says where its value comes from.
- Edits made offline are sent when the connection is back, without opening the piece again.
- Page turns, changes of mode and writing are faster on a tablet.
- Reading a born-digital PDF is better, above all on percussion parts: multi-bar rests, line breaks, bars the first engine ran together or dropped, one head for two lengths, signs named by their shape, rehearsal marks and pitches are taken from the PDF's own drawing. The measurements are in `NOTES.md`.
- The server has to be updated to this release too.

## 0.6.2

- Select and Write are a switch at the top of the editor, one tap either way.
- A drum button chooses what your next tap writes: pick the length and the drum, then tap the beat. "By height" writes the drum you tap. With notes selected, a drum button makes them that drum.
- A tap anywhere on a note's head selects it, the hole of a half note too, and a finger may be a little beside it. One note selected shows no box or handles.
- A note pulled up or down moves with your finger, place by place, and lands where it was shown.
- Sweep sideways to turn the page when the page fits the screen; made larger, a sweep moves the page as before.
- The tools at the bottom open at the tab for what you select: a note opens Notes, a dynamic Dynamics.
- Undo and redo are immediate: they show the page as it was, without drawing it again.
- Pinching the page is smooth: it is drawn larger while your fingers move and laid out once when they lift.
- A note being written is drawn ahead with its stem, as it will look.

## 0.6.1

- A rolled cue note is drawn with its roll strokes; before, the small notes lost them in the drawing, though they were in the file and played.
- A note that sounds sharp, flat or natural is drawn with that sign even where the reading wrote none, so a wrong note can no longer look like the page.
- After a "note = note" mark the tempo shown counts in the time signature's beat again: 180 a quarter in 3/4, not 360 an eighth.

## 0.6.0

- A press now shows in the same instant: a note being written stands where it will go before the page is drawn, and the page follows within about a tenth of a second.
- Before a note is written you see where it goes and what it is: "Snare drum · Beat 3", "F♯5 · Beat 2 and". A tap writes when the finger is lifted, and a finger that scrolls writes nothing.
- Hold a finger still to aim a note up and down the staff, and pull a selected note up or down to change it.
- On a drum staff each place is its drum, cymbals get a cross by themselves, up and down go drum by drum, and the drums have buttons.
- The lengths, rest, small note, tie and triplet stay at the bottom while you write.
- Small notes (cues) can be written and made with Q. They are drawn small and play with the instrument named over them.
- A bar-repeat sign can be put on bars.
- Signs a page draws too seldom to be named by vote are named by their shape: a staccato dot, roll strokes drawn as one
  character, a cautionary accidental in brackets. Bars that held one can now be read from the drawing.
- A fermata over a rest in a bar of rests is written where the page draws it, and so is one drawn in a rarely used font.

## 0.5.0

- Editing is much faster. The page is drawn on your own device, and a press shows at once. The server is only needed to save. Where a device cannot do it, the server draws as before.
- Playback has its speed in BPM, the piece's own tempo to begin with, and follows the piece when it changes.
- Play starts at the bar you marked, every time. Moving the mark while it plays goes on from there, and the button stays right.
- Names over the staff are followed in more places: wood block, bongos, tambourine and others were missed by their short names. Saucer is a new sound.
- Small notes that show what another player plays are no longer played as yours.
- Every doubt has a number that stays the same, so you can write "doubt 12". Pressing Show goes to the right page and bar, also for doubts about a whole page or line.
- The count on a piece is of the doubts left to answer.
- The server has to be updated to this release too.

## 0.4.0

- Listen to a piece where you read it: the headphones in the viewer play it, mark the bar that sounds and turn the page. Tap a bar to go on from there.
- It plays with recordings of real instruments: about 170 sounds of 90 percussion instruments, with rolls, bows, mallets and brushes where there are recordings of them, and the common others. Who made them is under Settings, About.
- Changes of instrument over the staff are read in English, Norwegian, Italian, German and French, and it plays the right sound from that beat. So are words like bowed, soft mallets and snares off.
- Where the page does not settle which instrument is meant, the doubt asks, with a list you can search and listen to. The same list is in the editor, under Text, Change of instrument.
- The paper is 10:16 unless you choose another, for everything, a set list or a piece, and it is the same on all your devices.
- Hold Ctrl to pick single notes, anywhere in the piece. On a touch screen, One by one does the same.
- A multi-bar rest can be broken up to write inside it.
- A new icon.
- The server has to be updated to this release too.

## 0.3.0

- Proofread and the doubts show the same page as when you play: the same paper, size, titles and print, with the scan beside it and the bar you chose outlined on it.
- Correct it, on a bar in Proofread or on a doubt, opens the editor at that bar. Saving goes back to where you were.
- The editor plays the music. Play, or Space, starts at the selected bar and the page goes along. You can go slower or faster, have a click, and choose which instruments sound.
- Instruments can be put into a score, taken out, moved and renamed, under Piece in the editor.
- A part for each player: every instrument of a score can be written out as a piece of its own, with the score's tempo marks, rehearsal letters and repeats. Write them out again after a change and they stay in their set lists, with their markings.
- A new piece for one instrument no longer prints the instrument's short name before every line.
- The Library says which pieces were written here and which are parts of a score.
- The server has to be updated to this release too.

## 0.2.0

- The editor is a notation editor, and it is the viewer with other tools: the same paper, size and titles as when you play. It opens from the viewer and closes to the same page.
- New piece, in the Library: an empty piece with the instruments, time, key and number of bars you choose.
- You can write multi-bar rests, crescendos and other lines, dynamics, articulation, ornaments, rolls, slurs, grace notes, sticking, lyrics, chord symbols, tempo and other texts, rehearsal marks, repeats and endings, segno and coda, upbeats, and four voices on a staff.
- Select a stretch of music by dragging over it. With a finger, hold still for a moment first. The selection can be emptied, copied, moved by octaves or half tones, and given a slur, a crescendo or any other mark. Its bars can be taken out.
- What you copy can be pasted in another piece, over the music there or as new bars.
- Empty bars in a row can be drawn as multi-bar rests by themselves. It is in the viewer's settings, for everything, a set list or one piece.
- A new logo.
- The server has to be updated to this release too.

## 0.1.5

- Android: a piece in full screen has all of the screen. The strip beside a camera in the screen was left black, where the status bar had been. The viewer's own buttons stay clear of it.
- The paper's shape is a setting: this device's screen, 10:16, 9:16, 3:4, A4, Letter, 16:10 lying down, or Dynamic. As it comes it is the shape of your tablet's screen, and a piece has the same pages whichever way the tablet is held. Dynamic is how it was before: laid out again when the tablet is turned.
- On a computer the paper is A4 unless another shape is chosen.
- Large print is a setting of its own and works with every shape. What you had chosen is kept.
- Two settings changed quickly one after the other on the Settings page are both kept. The second could undo the first.

## 0.1.4

- The app keeps the whole library on the device: the engraving and the scan of every piece, your markings, set lists, doubts and feedback. With no network it starts and everything opens, also pieces never opened on that device before.
- With no network you can play, write on a page, make and change set lists, rename and delete pieces, answer doubts, proofread, and add uploads. It is kept on the device, also if the app is closed, and sent in order when the server can be reached again. The top bar says Offline and how much is waiting.
- If the server does not accept something you did offline, Settings says what and why. Nothing is dropped without a word.
- The editor, taking a suggested bar and having a scan read need the server, and say so.
- Settings, Without a network, shows how much is on the device and when it was last brought up to date, and turns it off. Signing out removes it.
- Markings not yet sent are kept in a larger place than before and are sent for every piece, not only the one that is open.
- A new version of a piece is drawn ahead for the screens you use, so it opens at once.

## 0.1.3

- In the apps, the staff lines, stems and barlines were missing from the music in the editor, Review and Proofread. This came with 0.1.2 and is fixed. The browser was never affected.
- On a tablet the editor gives the music the whole screen. Scan, Bar, Piece, Doubts and Changes open from buttons over the music and close again; the scan opens above the music, the others in a window on top of it.
- The editor, Review and Proofread show the top of the piece as the viewer does, with each instrument named once.
- A piece opens in full screen on a tablet, without the status bar and the navigation bar. Swipe in from the edge to see them for a moment. Settings, On this device turns it off. The full screen button in the viewer works in the apps.
- The viewer lays the lines out for the screen they are shown on, so a tall tablet gets more lines on a page and no empty band above and below. Turn the tablet and the pages are laid out again. The viewer's settings still have the A4 sheet.
- Two fingers hold a page closer, also while you write on it. One finger moves it, and the button with the percentage goes back to the whole page.
- A page with a system taller than the page was cut off at the bottom. It is now made to fit.
- Upload takes many files at once. Each PDF becomes a piece, images are the pages of one piece or a piece each, and you can give each a title before it is sent.
- Upload can keep a scan without reading it. You can play from it and write on it like any piece, and have it read later from the Library or the Upload list.
- Uploading more than three pieces to be read says first that it takes a while.
- Pressing two of the viewer's settings quickly no longer loses the first.
- The server has to be updated to this release too. With an older one the engraving cannot be laid out for the screen.

## 0.1.2

- The app says when there is a newer version and updates itself. On Windows, and with the AppImage, Update downloads it, puts it in and starts the app again. On Android it downloads it and opens Android's installer, which asks you to confirm; the first time it also asks whether Sheeets may install apps. For a `.deb` or an `.rpm` it names the file and links to it.
- The notice never shows over a piece on the stand or in the editor, and nothing is installed while one is open. Not now puts it off for a week.
- A mark in Proofread and an answer in Review show the moment you press, and the next doubt is there at once. They are sent to the server afterwards, in order, and the app says so if one could not be saved.
- The editor draws only the page you are on after each change, and opens faster. The next pages and scans are fetched before you turn to them.
- On Android the page stays clear of the status bar, the navigation bar and the keyboard. The clock and the battery used to be drawn over the top bar and its buttons.
- A piece already opened on a device is shown as the server draws it now. A better drawing, or a new name for the piece, used to stay unseen there.
- Settings, About has a button that looks for a new version, and a switch for looking when the app starts.
- This version still has to be installed by hand, over the one you have. Later ones come through the app.

## 0.1.1

- The viewer can show or hide the words beside the music: tempos, how to play, and changes of instrument, each on its own or all at once. Words that are not tempos can stand as in the piece, or all above or all below the staff.
- Several instruments at the top of a part stand under each other, one on each line. The viewer's settings put them back on one line with commas.
- The editor writes, changes, moves and takes out the words over and under the staff and the rehearsal marks. Tap a word on the page to come to its bar.
- The editor has a button for a fermata.
- A doubt says what was changed in its bar, where it used to say only that something was. The new kinds of doubt have their own sentences.
- A page with many pen marks takes less work at the moment it is turned.
- The words, the instruments and the editor need a server from this release. With an older one the rest works as before.

## 0.1.0

- Sheeets has an app for Windows, Linux and Android. It is the same interface the server gives a browser, in a window of its own: the library, upload, review, the editor, set lists and the viewer on the stand.
- The app asks for your server's address the first time it starts and keeps it. Settings shows the address and changes it; changing it signs the device out.
- A server on another machine has to be reached over `https://`. Plain `http://` is accepted for a server on the same device only.
- The server has to be one that lets the apps in, which Sheeets does from this release on. An older server answers a browser and not the app, and the app says so.
- The app reads no page itself and keeps nothing offline yet. Every page comes from the server, so the device has to be online to open a piece; pages already opened stay turnable until the app is closed.
- Windows: a setup program for x64 and ARM64, installed for the current user without asking for Administrator. Linux: a `.deb`, an `.rpm` and an AppImage, for x86-64 and ARM64. Android: one APK for 64-bit and 32-bit ARM.
