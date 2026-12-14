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

The page opens on a **Setup** tab with six steps. Each one ticks itself off when it's done, so you can leave and come back. Here is what you'll do.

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

### 4. In ProPresenter: bring in the plan
1. In ProPresenter's Settings, log in to **Planning Center** (look under *Services*, or *Integrations* in newer versions) and click **Allow**.
2. Click the **+** next to the library and choose **Planning Center Service**.
3. Pick your service and the plan, then **Select**. It appears as a playlist named after the date.
4. Songs with the same name as one in your library link automatically. For any that don't, click **Link** and choose the song.

### 5. Run the first check
Press **Run the check**. You'll see the results in a few seconds.

### 6. Run it automatically
Turn on **Run it automatically**. From then on, the check runs by itself every time you start this Mac and sign in. If everything matches you just get a notification. If something is different, the results page opens.

---

## Every Sunday

1. Turn on the computer and sign in. (Make sure the week's plan has been brought into ProPresenter as in step 4, and ProPresenter is open.)
2. You'll get a notification, or the results page will open by itself.
3. Fix anything it flags, press **I fixed it, re-check**, and you're done.

---

## Reading the results

Each song is either a green **Matches** or shows what's different. Planning Center is treated as the correct version. The two columns show what Planning Center says and what ProPresenter has, with the differing words highlighted.

| You see | It means |
|---|---|
| **Different words** | The words aren't the same. |
| **Missing in ProPresenter** | Planning Center plays a section that ProPresenter doesn't. |
| **Extra in ProPresenter** | ProPresenter plays something Planning Center doesn't. |
| **Found it: Planning Center's "Verse 3" is ProPresenter's "Verse 5"** | The right words are in the song, but ProPresenter is playing the wrong group. ProPresenter picks groups by name. |
| **Easiest fix** | The exact order of groups ProPresenter should play to match Planning Center. |
| **Start over from SongSelect (CCLI)** | The song is far off. See below. |

Capital letters, punctuation, line breaks and apostrophe spellings (like *myst'ry* and *mystery*) are ignored. Only the words and their order count.

### Fixing a song
- **Small wording differences:** use **Show in ProPresenter** to jump to the song, then **Copy correct text** to paste the right words in.
- **Wrong verse playing:** follow the **Easiest fix** order, either by editing the song's arrangement in ProPresenter or by renaming its groups so the names match Planning Center's.
- **Way off, or lots to fix:** it's usually quicker to **delete the song from ProPresenter and import it again from SongSelect (CCLI)**. Planning Center's lyrics most likely came from there too. Deleting removes the song everywhere in ProPresenter, so make sure no other playlist still needs the old copy.

After fixing, press **I fixed it, re-check** to confirm.

---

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
