# TestFlight checklist (native Mac app)

Do these steps once Apple finishes moving the developer account to Cinder and Crown LLC. They take about an hour, most of it waiting on Apple's pages.

Facts used below:

- App: **Pentecost Box**, bundle id **com.cinderandcrown.pentecostbox.native**, macOS 26 or later, Apple Silicon.
- Version: marketing version comes from `APP_VERSION` in `apple/scripts/versions.env` (now 0.1.0). The build number is the GitHub run number unless you type one.
- The team id is written here only as **YOUR_TEAM_ID**. Never paste the real team id, a .p12, a .p8, or a password into chat, a commit, or an issue.
- Only the Account Holder can accept agreements. The Account Holder or an Admin can create certificates and profiles.

## 1. Confirm the account

1. Sign in at https://developer.apple.com/account.
2. Open **Membership details**. The entity name must be **Cinder and Crown LLC**. Note the Team ID (10 characters) somewhere private.
3. Sign in at https://appstoreconnect.apple.com. Open **Business** and accept any agreement that is waiting. A free app needs only the standard agreement. Charging money also needs the Paid Apps agreement, tax, and banking.

## 2. Register the bundle id

1. Go to **Certificates, Identifiers & Profiles > Identifiers** and click **+**.
2. Choose **App IDs**, then **App**.
3. Description: `Pentecost Box Native`. Bundle ID: **Explicit**, `com.cinderandcrown.pentecostbox.native`.
4. Leave every capability off. App Sandbox is set in the app itself, not here. Click **Register**.

## 3. Make the two certificates

The Mac App Store needs two: one signs the app, one signs the installer package.

1. Make a certificate signing request (CSR). Either:
   - **On any Mac:** Keychain Access > Certificate Assistant > Request a Certificate From a Certificate Authority. Use the LLC's email, choose **Saved to disk**. The private key stays in that Mac's keychain.
   - **On the box (no Mac needed):**
     ```bash
     mkdir -p ~/.secrets/pentecost/mas && cd ~/.secrets/pentecost/mas && chmod 700 .
     openssl req -new -newkey rsa:2048 -nodes -keyout distribution.key -out distribution.csr -subj "/CN=Cinder and Crown LLC/O=Cinder and Crown LLC/C=US"
     openssl req -new -newkey rsa:2048 -nodes -keyout installer.key -out installer.csr -subj "/CN=Cinder and Crown LLC/O=Cinder and Crown LLC/C=US"
     ```
2. In **Certificates**, click **+**, choose **Apple Distribution**, upload the CSR, and download `distribution.cer`.
3. Click **+** again, choose **Mac Installer Distribution**, upload a CSR (the second one if you made two), and download `mac_installer.cer`.
4. Turn each into a password-protected .p12:
   - **Mac:** double-click each .cer, then in Keychain Access > My Certificates right-click each one > Export as .p12 with a strong password.
   - **Box:**
     ```bash
     cd ~/.secrets/pentecost/mas
     openssl x509 -inform DER -in distribution.cer -out distribution.pem
     openssl x509 -inform DER -in mac_installer.cer -out installer.pem
     openssl pkcs12 -export -legacy -inkey distribution.key -in distribution.pem -out apple_distribution.p12
     openssl pkcs12 -export -legacy -inkey installer.key -in installer.pem -out mac_installer.p12
     ```
     Each command asks for a password. Use a different strong one for each and keep them out of chat. `-legacy` makes a .p12 that macOS can import.

## 4. Make the provisioning profile

1. In **Profiles**, click **+**.
2. Under **Distribution**, choose **Mac App Store Connect**. Click Continue.
3. Profile type **Mac**. App ID `com.cinderandcrown.pentecostbox.native`.
4. Pick the **Apple Distribution** certificate from step 3.
5. Name it `Pentecost Box Native Mac App Store`. Download the `.provisionprofile` file.

## 5. Create the app record in App Store Connect

1. **Apps > + > New App**.
2. Platform **macOS**. Name **Pentecost Box** (if Apple says it is taken, use a variant such as **Pentecost Box Live**). Primary language **English (U.S.)**.
3. Bundle ID: pick `com.cinderandcrown.pentecostbox.native`. SKU: `pentecostbox-native-mac`. User access: Full Access.
4. Under **App Privacy**, choose **Data Not Collected**. This matches `apple/PentecostBoxNative/PrivacyInfo.xcprivacy`.
5. Category: **Utilities** (the app says `public.app-category.utilities`).

## 6. Make the App Store Connect API key

1. **Users and Access > Integrations > App Store Connect API > Team Keys**. Click **+**.
2. Name `GitHub TestFlight`, access **App Manager**. Click Generate.
3. Download `AuthKey_XXXXXXXXXX.p8`. Apple lets you download it only once. Store it in `~/.secrets/pentecost/mas/`.
4. Note the **Key ID** and the **Issuer ID** shown on that page.

## 7. Add the GitHub secrets

Run these from the box or a Mac in the folder with the files. `gh secret set` reads the value from the pipe, so nothing is printed. On a Mac use `base64 -i FILE` instead of `base64 -w0 FILE`.

```bash
R=cinderandcrown/pentecost-box
gh secret set APPLE_TEAM_ID -R $R                 # type the 10-character team id at the prompt
base64 -w0 apple_distribution.p12 | gh secret set MAS_APP_CERT_P12 -R $R
gh secret set MAS_APP_CERT_PASSWORD -R $R         # type the .p12 password at the prompt
base64 -w0 mac_installer.p12 | gh secret set MAS_INSTALLER_CERT_P12 -R $R
gh secret set MAS_INSTALLER_CERT_PASSWORD -R $R
base64 -w0 Pentecost_Box_Native_Mac_App_Store.provisionprofile | gh secret set MAS_PROVISIONING_PROFILE -R $R
gh secret set ASC_KEY_ID -R $R                    # the Key ID from step 6
gh secret set ASC_ISSUER_ID -R $R                 # the Issuer ID from step 6
gh secret set ASC_KEY_P8 -R $R < AuthKey_XXXXXXXXXX.p8
gh secret list -R $R                              # names only; should show all 9
```

## 8. Build, then upload

The workflow is `.github/workflows/native-testflight.yml` ("Native Mac app to TestFlight"). It checks for all 9 secrets first and stops with their names if any is missing. Pushing a tag needs Nicholas's yes.

1. **Build only (recommended first).** This signs and exports the .pkg without sending it to Apple:
   ```bash
   git tag native-appstore-0.1.0-1 origin/swift-native && git push origin native-appstore-0.1.0-1
   ```
   Watch it with `gh run list -R cinderandcrown/pentecost-box --workflow native-testflight.yml --limit 1`. A green run means the certificates, profile, and team all match.
2. **Upload to TestFlight:**
   ```bash
   git tag native-testflight-0.1.0-1 origin/swift-native && git push origin native-testflight-0.1.0-1
   ```
   If the workflow file is on the default branch by then, you can instead use **Actions > Native Mac app to TestFlight > Run workflow** and tick **Upload**.
3. Wait for Apple to process the build (often 10 to 30 minutes). It appears under **App Store Connect > the app > TestFlight**.
4. Export compliance: the app declares `ITSAppUsesNonExemptEncryption = NO` because it uses only standard HTTPS/TLS. Confirm that is still true before the first upload. If not, change it in `apple/PentecostBoxNative/Info.plist`.
5. Create an **Internal Testing** group, add Nicholas's Apple ID, and add the build. Install it on the Mac mini with the **TestFlight** app from the Mac App Store.

For each new build, bump the build number (the run number does this) or the marketing version in `apple/scripts/versions.env`.

## 9. Before outside testers or App Review

1. A privacy policy URL, for example a page on https://cinderandcrown.si.
2. Screenshots of the Models window and the console (Mac sizes, such as 2880 x 1800).
3. Review notes: "Models download on first run from Hugging Face and GitHub into the app container. The app serves a caption page to phones on the local Wi-Fi (port 8080). The bundled programs whisper-server, llama-server, and sherpa-onnx-offline-tts are open-source (MIT and Apache-2.0) and run inside the app's sandbox."
4. External testers need Beta App Review, which Apple usually finishes within a day or two.

## If a step fails

| Message | Fix |
|---|---|
| "Missing secrets: ..." | Add the named secrets (step 7). |
| "no Apple Distribution identity for the team" | The .p12 is for another team or is the wrong certificate type. Redo step 3. |
| "the profile is not for com.cinderandcrown.pentecostbox.native" | Make the profile for that App ID (step 4). |
| "the profile lists devices" | That is a development profile. Make a **Mac App Store Connect** distribution profile. |
| Upload error about the bundle id or app record | Create the app record (step 5) with the same bundle id. |
| Upload error about the key | The key needs App Manager access, and ASC_KEY_P8 must be the whole .p8 text. |
