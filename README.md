# Lyrics Check for ProPresenter and Planning Center

**Do the words on your slides match the song in Planning Center?** This little app checks, and tells you exactly what's different and the quickest way to fix it.

It compares every song in your service plan, line by line and in the order Planning Center says it should be sung. It never changes anything in ProPresenter or Planning Center. It only looks and tells you.

---

## What you need

- A **Mac** with **ProPresenter** (version 7.9 or newer; tested with ProPresenter 22) that is already connected to Planning Center.
- A **Planning Center Services** login.
- About 10 minutes, once.

---

## Get it

1. At the top of this page, click the green **Code** button, then **Download ZIP**.
2. Open your **Downloads** folder and double-click the ZIP to unpack it.
3. Open the unpacked folder and **double-click `Lyrics Check.command`**.

A page opens in your web browser. That's the app.

**If your Mac says it "cannot be opened" or "can't verify the developer":** this is normal for anything downloaded outside the App Store. Right-click (or Control-click) `Lyrics Check.command`, choose **Open**, then click **Open**. On newer Macs you may instead need to go to **System Settings → Privacy & Security**, scroll down, and click **Open Anyway** next to the message about this file.

**If it asks to install "command line developer tools":** click **Install**, wait for it to finish (a few minutes), then double-click `Lyrics Check.command` again. This is a free add-on from Apple.

---

## First-time setup

The first time, the page opens on a **Setup** tab with six steps. Each one ticks itself off when it's done and then folds away, so you can leave and come back. **You only do this once.** After your first check, the app remembers and opens straight to the results every time. Here is what you'll do.

### 1. In ProPresenter: turn on the network
Open ProPresenter, then the menu **ProPresenter → Settings → Network**, and tick **Enable Network**. (The app can also open ProPresenter for you with this turned on if it's closed.)

### 2. In Planning Center: make a token
1. Go to [api.planningcenteronline.com/oauth/applications](https://api.planningcenteronline.com/oauth/applications) and sign in.
2. Scroll to **Personal Access Tokens** and click **New Personal Access Token**.
3. Name it anything, like "Lyrics Check", and create it.
4. Copy the **Application ID** and the **Secret**. The Secret is only shown once, so keep that page open until you've pasted it into the app.
5. Paste both into the Setup page and click **Save and test**.

They're checked with Planning Center first, then kept in your Mac's Keychain (the same place your passwords live). They are never saved in a file.

### 3. Choose your service
Pick the service your plans live under (for example "Sunday Worship").

### 4. In ProPresenter: bring in the plan (you'll repeat this before each service)
1. In ProPresenter's Settings, log in to **Planning Center** (look under *Services*, or *Integrations* in newer versions) and click **Allow**.
2. Click the **+** next to the library and choose **Planning Center Service**.
3. Pick your service and the plan, then **Select**. It appears as a playlist named after the date.
4. Songs with the same name as one in your library link automatically. For any that don't, click **Link** and choose the song.

### 5. Run the first check
Press **Check the songs now**. You'll see the results in a few seconds.

### 6. Run it automatically
Turn on **Run it automatically**. From then on, the check runs by itself every time you start this Mac and sign in, and the results page opens so you can see at a glance whether you're ready.

---

## Before each service

1. Turn on the computer and sign in. (Make sure the plan has been brought into ProPresenter as in step 4, and ProPresenter is open.)
2. The results page opens by itself (you'll also get a notification if your Mac allows them).
3. Fix anything it flags, press **I fixed it, check again**, and you're done.

---

## Reading the results

The big banner at the top tells you where you stand: a green **You're ready**, or a red **"N songs need fixing"**. Songs that are fine are tucked into one **good to go** line.

Every song that needs fixing has a blue box with **the one best thing to do**:

| The blue box says | What to do |
|---|---|
| **ProPresenter is playing the wrong verses** | The right words are already in the song. Change the song's order in ProPresenter to the one shown (for example *Verse 1 → Chorus → Verse 2 → Chorus → Verse 5…*). |
| **This song is quite different from Planning Center** | Delete the song in ProPresenter and import it again from SongSelect (CCLI). Planning Center's lyrics most likely came from there too. Deleting removes the song everywhere in ProPresenter, so make sure no other playlist still needs the old copy. |
| **N things to fix** | Correct the listed differences in ProPresenter. |

Under the box, **See what's different** shows the exact words side by side: what Planning Center says and what ProPresenter has, with the differences highlighted. Capital letters, punctuation, line breaks and apostrophe spellings (like *myst'ry* and *mystery*) are ignored. Only the words and their order count.

The buttons:

- **Show in ProPresenter** jumps ProPresenter to that song.
- **Copy correct text** copies Planning Center's wording so you can paste it in.
- **ProPresenter is right** keeps ProPresenter's version and stops flagging it. You can undo it under *kept as ProPresenter's version*. If the words ever change, it's flagged again.
- **I fixed it, check again** re-checks so you can see the song turn green.

**Which plan does it check?** The next upcoming plan in Planning Center, whatever day it's on (a Thursday Christmas Eve plan counts too). The page names it at the top, for example *Thursday, December 24*. To check a different plan, pick its date in **Which plan** next to **Check again**, then press **Check again**. Press **Next plan** to go back.

Planning Center is the master copy. If you decide ProPresenter is the one that's right, press **ProPresenter is right**.

## If something goes wrong

| Message | What to do |
|---|---|
| *ProPresenter isn't running* | Open ProPresenter, or use the button on the **Setup** tab. |
| *Its network setting is off* | ProPresenter → Settings → Network → tick **Enable Network**. |
| *ProPresenter is now using port …* | Click **Use the new port** on the Setup tab. |
| *ProPresenter has no playlist named …* | The plan hasn't been brought into ProPresenter yet (Setup step 4). |
| *Planning Center rejected that login* | Make a new token (Setup step 2) and paste it in again. |
| The page doesn't open | Double-click `Lyrics Check.command` again. |
| Nothing happens on startup | Check **Settings → Run at startup** says *On*. |

---

## Privacy

Everything stays on your Mac. The app only talks to Planning Center (to read your plan's songs) and to ProPresenter on your own computer. Your Planning Center login is stored in the Mac Keychain.

## Turning it off or removing it

On the **Setup** tab, turn off **Run it automatically**. To remove the app, delete the folder. To also remove your saved login, open **Keychain Access** and delete the two items starting with `pco-`.

---

*Developers: see [DEVELOPERS.md](DEVELOPERS.md).*
