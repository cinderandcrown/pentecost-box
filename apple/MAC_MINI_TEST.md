# Mac mini test (Dec 25, 2026)

This is the first run of the native Pentecost Box on a real Mac. It uses the build from GitHub that is not signed by Apple, so it does not need the Apple developer account. Plan about an hour, most of it for model downloads.

You need: the M6 Mac mini on macOS 26 or later, an internet connection for the downloads, a microphone (built-in, USB, or the sound board), and a phone on the same Wi-Fi.

## 1. Get the app

1. On the Mac mini, sign in to GitHub as **cinderandcrown** and open https://github.com/cinderandcrown/pentecost-box/actions/workflows/native-macos-compile.yml.
2. Click the newest green run on the **swift-native** branch.
3. Under **Artifacts**, download **PentecostBoxNative-unsigned-N** (N is the run number). GitHub keeps it for 60 days.
4. Double-click the downloaded zip, then double-click the zip inside it. You get **PentecostBoxNative.app**.
5. Drag it into **Applications**.
6. Open **Terminal** and run this once. It removes the "downloaded from the internet" flag, which macOS uses to block apps that Apple has not notarized:
   ```bash
   xattr -dr com.apple.quarantine /Applications/PentecostBoxNative.app
   ```

If you would rather build it on the Mac: install Xcode 26 from the App Store, then run
```bash
brew install xcodegen cmake
git clone -b swift-native https://github.com/cinderandcrown/pentecost-box && cd pentecost-box
apple/scripts/build-helpers.sh && apple/scripts/archive-appstore.sh unsigned
```
and use `apple/build/export/PentecostBoxNative-unsigned.zip`.

## 2. First launch

1. Open **PentecostBoxNative** from Applications. If macOS still refuses, open **System Settings > Privacy & Security**, scroll down, and click **Open Anyway**.
2. A flame appears in the menu bar. There is no Dock icon.
3. Allow the **microphone** when asked. If you missed it, choose **Allow Microphone...** in the flame menu.
4. If macOS asks whether the app may **accept incoming network connections**, click **Allow**. Phones need this.

## 3. Pick and download models

1. Flame menu > **Choose Models...**. The Models window opens.
2. The top line shows the Mac's memory. Each stage has one **Recommended** model for that amount of memory.
3. Click **Download Selected**. Each row shows a progress bar, then "Checking SHA-256...", then **Downloaded**.
   - 16 GB Mac: about 5.3 GB. 24 to 32 GB: about 7.9 GB. 48 GB or more: about 11 GB.
4. When everything says Downloaded, click **Check** on one model. It should say **Checked: matches**.
5. Write down how long the downloads took and any red message.

## 4. Live test

1. Flame menu > **Start** (it may already say Running).
2. Flame menu > **Open Console in Browser**. Set an admin PIN.
3. On the phone, open the address the menu shows under "Phones join at". Pick a language.
4. Talk into the microphone for two minutes, in English and then in Spanish or Portuguese if you can.
5. Check:
   - Captions show up on the phone within a few seconds.
   - Translations are real sentences, not the English text again.
   - English, Spanish, and Brazilian Portuguese can be heard with **Listen** on the phone.

## 5. Model switching

1. In the Models window, pick **Whisper Small** under Speech recognition. Talk again. Captions should keep coming after a few seconds.
2. Pick **No helper** under Helper assistant. Nothing else should change.
3. Pick **Captions only** under Spoken voice. Phones stop speaking but keep captions.
4. Click **Delete** on a model you are not using. Its row should say **Not downloaded**.
5. Quit the app (flame menu > Quit) and open it again. Your picks should still be selected.

## 6. Sandbox checks

The app runs in Apple's App Sandbox, the same way the App Store version will.

1. Flame menu > **Open Data Folder**. The path should contain `Library/Containers/com.cinderandcrown.pentecostbox.native`.
2. The models are under `Data/Library/Application Support/PentecostBox/models` in that folder.
3. Helper logs are in `Data/Library/Logs/PentecostBox` (`speech.log`, `translator.log`, `assistant.log`).
4. Built-in self-test. In Terminal:
   ```bash
   PBOX_SELF_TEST=1 PBOX_SELF_TEST_HELPERS=1 PBOX_SELF_TEST_EXPECT_SANDBOX=1 /Applications/PentecostBoxNative.app/Contents/MacOS/PentecostBoxNative; echo "exit $?"
   ```
   It should end with `pbox-self-test: self-test passed` and `exit 0`.

## 7. What to send back

| Check | Result |
|---|---|
| App opened (and whether Open Anyway was needed) | |
| Microphone and incoming-connections prompts appeared | |
| Memory shown and models recommended | |
| Download time and any errors | |
| Captions on the phone, and the delay | |
| Translation quality, one or two examples | |
| Spoken voice worked | |
| Model switching and delete worked | |
| Self-test exit code | |

If something fails, send a screenshot and the three log files from step 6.

Because this build is signed only "ad hoc", macOS may ask for microphone permission again after each new build. The TestFlight build will not do that.
