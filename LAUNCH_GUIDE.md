# Invoice Suite — Complete Launch & Build Guide

> A step-by-step walkthrough for setting up, building, and running Invoice Suite on macOS, in the browser, and on an iOS device.

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [Clone & Install](#2-clone--install)
3. [Run in Browser (Development)](#3-run-in-browser-development)
4. [Build for Production](#4-build-for-production)
5. [Run on iOS Simulator](#5-run-on-ios-simulator)
6. [Run on a Physical iPhone](#6-run-on-a-physical-iphone)
7. [Publish to the App Store](#7-publish-to-the-app-store)
8. [Project Structure Reference](#8-project-structure-reference)
9. [Troubleshooting](#9-troubleshooting)

---

## 1. Prerequisites

Make sure the following are installed before proceeding.

| Tool | Minimum Version | How to Check | Install |
|------|----------------|--------------|---------|
| **Node.js** | 16+ | `node -v` | [nodejs.org](https://nodejs.org) |
| **npm** | 8+ | `npm -v` | Bundled with Node |
| **Xcode** | 14+ | `xcode-select -p` | Mac App Store |
| **Xcode Command Line Tools** | — | `xcode-select --install` | Terminal |
| **CocoaPods** | 1.12+ | `pod --version` | `sudo gem install cocoapods` |
| **Apple Developer Account** | — | [developer.apple.com](https://developer.apple.com) | Required for device builds |

<!-- SCREENSHOT: screenshot_prerequisites.png -->
<!-- Caption: Terminal output showing Node, npm, and Xcode versions -->
`[Screenshot Placeholder: Terminal showing version checks]`

---

## 2. Clone & Install

### 2.1 Get the source code

```bash
cd ~/Desktop/IOS-Dev-App
git clone <repository-url> Invoice-MVP-ios
cd Invoice-MVP-ios
```

> **Project root:** `~/Desktop/IOS-Dev-App/Invoice-MVP-ios/`

### 2.2 Install npm dependencies

```bash
npm install
```

This installs all dependencies listed in `package.json`, including:
- **Runtime:** React 19, Ionic React 8, Capacitor 8, SocialCalc engine, jsPDF, html2canvas, Chart.js
- **Dev:** Vite 7, TypeScript 5.9, Vitest, Cypress, ESLint

<!-- SCREENSHOT: screenshot_npm_install.png -->
<!-- Caption: Successful npm install output -->
`[Screenshot Placeholder: npm install completing successfully]`

### 2.3 Verify the install

```bash
npx cap doctor
```

This checks that Capacitor, the iOS platform, and native dependencies are all healthy.

---

## 3. Run in Browser (Development)

This is the fastest way to develop and test UI changes.

### 3.1 Start the dev server

```bash
npm run dev
```

Vite starts on **http://localhost:3000** with hot module replacement enabled.

**Config reference:** `vite.config.ts`
```
server.port = 3000
server.host = true
server.strictPort = true
```

### 3.2 Open in browser

Navigate to `http://localhost:3000` in Chrome or Safari. The app loads with:

1. **`main.tsx`** runs → calls `initializeEdgeToEdgeStatusBar()` and `initializeDataLayer()`
2. **`App.tsx`** renders → `InvoiceProvider` wraps the router
3. First-time users see the **Onboarding** page; returning users go to the **Dashboard**

<!-- SCREENSHOT: screenshot_browser_dev.png -->
<!-- Caption: App running in Chrome at localhost:3000 showing the Dashboard -->
`[Screenshot Placeholder: App running in browser — Dashboard view]`

### 3.3 Open the invoice editor

From the dashboard, tap "New Invoice" → choose a template. The URL changes to:

```
http://localhost:3000/app/editor/invoice?template=1
```

The SocialCalc spreadsheet engine initialises inside the `#tableeditor` div.

<!-- SCREENSHOT: screenshot_editor_browser.png -->
<!-- Caption: Invoice editor with SocialCalc spreadsheet visible in the browser -->
`[Screenshot Placeholder: Invoice editor running in browser]`

### 3.4 Stop the dev server

Press `Ctrl+C` in the terminal.

---

## 4. Build for Production

### 4.1 Run the production build

```bash
npm run build
```

This runs two steps (defined in `package.json`):
1. **`tsc`** — TypeScript type-checking (target: ES2020, config: `tsconfig.json`)
2. **`vite build`** — Bundles and minifies into `dist/`

**Build output directory:** `Invoice-MVP-ios/dist/`

Production-specific settings (from `vite.config.ts`):
- Target: `es2020`
- Minifier: `esbuild`
- Sourcemaps: disabled
- `console` and `debugger` statements: stripped

<!-- SCREENSHOT: screenshot_build_output.png -->
<!-- Caption: Terminal showing successful vite build with file sizes -->
`[Screenshot Placeholder: Build output showing dist/ file sizes]`

### 4.2 Preview the production build locally

```bash
npm run preview
```

Opens a local server at `http://localhost:3000` serving the `dist/` folder. This is useful for verifying the production bundle before deploying to iOS.

---

## 5. Run on iOS Simulator

### 5.1 Sync web assets to the iOS project

```bash
npx cap sync ios
```

This command does three things:
1. Copies `dist/` → `ios/App/App/public/` (the WebView's root)
2. Updates native Capacitor plugin dependencies
3. Runs `pod install` inside `ios/App/`

**Key paths after sync:**

| What | Where |
|------|-------|
| Xcode project | `ios/App/App.xcodeproj` |
| Web assets (your built app) | `ios/App/App/public/` |
| Native config | `ios/App/App/capacitor.config.json` |
| App delegate | `ios/App/App/AppDelegate.swift` |
| Info.plist | `ios/App/App/Info.plist` |
| App icons | `ios/App/App/Assets.xcassets/` |

<!-- SCREENSHOT: screenshot_cap_sync.png -->
<!-- Caption: Terminal showing successful capacitor sync output -->
`[Screenshot Placeholder: npx cap sync ios completing successfully]`

### 5.2 Open in Xcode

```bash
npx cap open ios
```

This launches Xcode with the project at:
```
~/Desktop/IOS-Dev-App/Invoice-MVP-ios/ios/App/App.xcodeproj
```

<!-- SCREENSHOT: screenshot_xcode_open.png -->
<!-- Caption: Xcode opening the Invoice Suite project -->
`[Screenshot Placeholder: Xcode project navigator showing App structure]`

### 5.3 Select a simulator

1. In the Xcode toolbar, click the device selector (top-centre)
2. Choose a simulator, e.g. **iPhone 15 Pro**
3. Press **▶ (Run)** or `Cmd + R`

**Capacitor config reference** (`capacitor.config.ts`):
```typescript
{
  appId: "com.aspiring.invoicesuite",
  appName: "Invoice Suite",
  webDir: "dist",
  plugins: {
    StatusBar: {
      overlaysWebView: true,
      style: "DARK"
    }
  }
}
```

<!-- SCREENSHOT: screenshot_simulator_running.png -->
<!-- Caption: iPhone simulator showing the Invoice Suite onboarding screen -->
`[Screenshot Placeholder: iOS Simulator with Invoice Suite running]`

### 5.4 Testing in the simulator

Key things to verify:
- [ ] Onboarding flow completes and redirects to Dashboard
- [ ] Creating a new invoice loads the SocialCalc editor
- [ ] Cell editing opens the custom modal (not a browser prompt)
- [ ] Touch scrolling in the spreadsheet feels smooth
- [ ] Saving an invoice and returning to Dashboard shows it in the list
- [ ] PDF export generates and opens share sheet
- [ ] Hardware back button (swipe from left edge) follows the dismissal stack

---

## 6. Run on a Physical iPhone

### 6.1 Prerequisites

- Apple Developer account (free or paid)
- iPhone connected via USB or on the same Wi-Fi network
- Device registered in your developer account

### 6.2 Configure signing in Xcode

1. Open the project in Xcode (`npx cap open ios`)
2. Select **App** in the project navigator (left sidebar)
3. Go to the **Signing & Capabilities** tab
4. Check **"Automatically manage signing"**
5. Select your **Team** from the dropdown
6. Xcode will create a provisioning profile automatically

<!-- SCREENSHOT: screenshot_xcode_signing.png -->
<!-- Caption: Xcode Signing & Capabilities tab with team selected -->
`[Screenshot Placeholder: Xcode signing configuration]`

### 6.3 Select your device and run

1. Connect your iPhone via USB
2. In the device selector, choose your physical device
3. Press **▶ (Run)** or `Cmd + R`
4. On first run, you may need to trust the developer certificate on the iPhone:
   - Go to **Settings → General → VPN & Device Management** → tap your developer profile → **Trust**

<!-- SCREENSHOT: screenshot_device_running.png -->
<!-- Caption: Invoice Suite running on a physical iPhone -->
`[Screenshot Placeholder: Physical iPhone running the app]`

### 6.4 Privacy permissions

The app requests these permissions (defined in `ios/App/App/Info.plist`):

| Permission | Key | Reason |
|------------|-----|--------|
| Camera | `NSCameraUsageDescription` | Scanning documents |
| Photo Library | `NSPhotoLibraryUsageDescription` | Importing logos/signatures |
| Microphone | `NSMicrophoneUsageDescription` | Required by camera API |

---

## 7. Publish to the App Store

### 7.1 Prepare for release

1. Update version in `package.json` (currently `2.0.0`)
2. Update version and build number in Xcode:
   - **App target → General → Version** (e.g. `2.0.0`)
   - **App target → General → Build** (increment for each upload)
3. Run a clean production build:

```bash
npm run build
npx cap sync ios
```

### 7.2 Archive in Xcode

1. Select **Any iOS Device (arm64)** as the build target (not a simulator)
2. Go to **Product → Archive**
3. Wait for the archive to complete

<!-- SCREENSHOT: screenshot_xcode_archive.png -->
<!-- Caption: Xcode Organizer showing the completed archive -->
`[Screenshot Placeholder: Xcode Archive/Organizer window]`

### 7.3 Distribute

1. In the **Organizer** window (Window → Organizer), select the archive
2. Click **Distribute App**
3. Choose **App Store Connect** → **Upload**
4. Follow the prompts to upload the IPA

### 7.4 Submit in App Store Connect

1. Go to [appstoreconnect.apple.com](https://appstoreconnect.apple.com)
2. Select your app → create a new version
3. Add screenshots, description, and release notes
4. Select the uploaded build
5. Submit for review

<!-- SCREENSHOT: screenshot_appstore_connect.png -->
<!-- Caption: App Store Connect showing the submitted build -->
`[Screenshot Placeholder: App Store Connect submission page]`

---

## 8. Project Structure Reference

```
Invoice-MVP-ios/
├── index.html                    ← Web entry point
├── package.json                  ← Dependencies & scripts
├── vite.config.ts                ← Vite bundler config
├── tsconfig.json                 ← TypeScript config
├── capacitor.config.ts           ← Capacitor native bridge config
├── ionic.config.json             ← Ionic CLI config
│
├── src/                          ← All application source code
│   ├── main.tsx                  ← Bootstrap: init data layer → render <App>
│   ├── App.tsx                   ← Router setup & InvoiceProvider
│   ├── App.css                   ← Global styles
│   │
│   ├── pages/                    ← Full-screen views
│   │   ├── InvoicePage.tsx       ← Core editor (2,400 lines)
│   │   ├── InvoicePage.css
│   │   ├── DashboardHome.tsx     ← Analytics + recent invoices
│   │   ├── InventoryPage.tsx     ← Product/service CRUD
│   │   ├── BusinessInfoPage.tsx  ← Company info, logos, signatures
│   │   ├── SettingsPage.tsx      ← App preferences
│   │   └── OnboardingPage.tsx    ← First-launch wizard
│   │
│   ├── components/
│   │   ├── InvoicePage/          ← Editor sub-components
│   │   │   ├── socialcalc/       ← SocialCalc engine
│   │   │   │   ├── core/         ← 7 engine files (~1.1 MB JS)
│   │   │   │   ├── modules/      ← 13 adapter modules
│   │   │   │   └── index.js      ← Aggregated exports
│   │   │   ├── InvoiceSidebar/   ← Quick-insert panel
│   │   │   ├── CellEditModal/    ← Mobile cell editor
│   │   │   ├── FileMenu/         ← Export/share actions
│   │   │   └── Menu/             ← Overflow menu
│   │   ├── DashboardLayout.tsx   ← Tab bar + sidebar shell
│   │   ├── Files/                ← Invoice file list
│   │   └── Storage/              ← Legacy Capacitor Preferences wrapper
│   │
│   ├── contexts/
│   │   └── InvoiceContext.tsx    ← Global state
│   │
│   ├── services/
│   │   ├── local-template-service.ts  ← Invoice & template CRUD
│   │   ├── exportAsPdf.ts             ← Single-sheet PDF export
│   │   ├── exportAllSheetsAsPdf.ts    ← Multi-sheet PDF export
│   │   ├── exportAsCsv.ts            ← CSV export
│   │   └── invoiceEditingService.ts   ← Editing helpers
│   │
│   ├── data/                     ← Data access layer
│   │   ├── database.ts           ← Storage adapter
│   │   ├── schema.ts             ← Table name constants
│   │   ├── types.ts              ← TypeScript interfaces
│   │   ├── migration.ts          ← Legacy → current migration
│   │   ├── index.ts              ← initializeDataLayer() entry
│   │   └── repositories/         ← CRUD for each entity type
│   │
│   ├── utils/                    ← Helpers & utilities
│   ├── hooks/                    ← Custom React hooks
│   ├── theme/                    ← CSS variables (Ionic theme)
│   └── types/                    ← Shared TypeScript types
│
├── public/                       ← Static assets (copied to dist/)
│   ├── templates/                ← Invoice template JSON files
│   │   ├── meta/                 ← Template metadata
│   │   └── data/                 ← Template MSC + appMapping
│   └── fonts/                    ← Custom fonts
│
├── ios/                          ← Native iOS project
│   └── App/
│       ├── App.xcodeproj         ← Xcode project file
│       └── App/
│           ├── AppDelegate.swift
│           ├── Info.plist
│           ├── Assets.xcassets/
│           ├── capacitor.config.json
│           └── public/           ← Built web assets (after cap sync)
│
├── dist/                         ← Production build output
├── resources/                    ← Capacitor asset sources
├── paper/                        ← LaTeX engineering paper
└── ARCHITECTURE.md               ← Detailed data-layer docs
```

---

## 9. Troubleshooting

### `npm run dev` fails

```
Error: EADDRINUSE :::3000
```
**Fix:** Another process is using port 3000. Kill it:
```bash
lsof -ti:3000 | xargs kill
```

---

### `npx cap sync ios` fails with CocoaPods error

```
[error] Pods install failed. Update CocoaPods...
```
**Fix:**
```bash
sudo gem install cocoapods
cd ios/App && pod install --repo-update
```

---

### Xcode build fails — "Signing requires a development team"

**Fix:** Open Xcode → App target → Signing & Capabilities → select your Team.

---

### App crashes on launch (physical device)

**Likely cause:** Missing privacy permissions in `Info.plist`.

**Fix:** Ensure these keys exist in `ios/App/App/Info.plist`:
```xml
<key>NSCameraUsageDescription</key>
<string>Camera access for document scanning</string>
<key>NSPhotoLibraryUsageDescription</key>
<string>Photo library access for importing logos</string>
```

---

### SocialCalc grid doesn't render

**Likely cause:** The `#tableeditor` div is not in the DOM when SocialCalc tries to initialise.

**Fix:** The `initializeApp()` function in `InvoicePage.tsx` uses a `setTimeout(…, 100)` to wait for the DOM. If you see a blank editor, increase this delay or check the console for SocialCalc errors.

---

### Invoice not saving / "Spreadsheet not ready" toast

**Likely cause:** SocialCalc's workbook control hasn't fully initialised.

**Fix:** Wait a moment after the editor loads before saving. The `handleSaveClick()` function checks for `SocialCalc.GetCurrentWorkBookControl()` and shows a warning if it's not ready.

---

## Quick Reference: Common Commands

| What you want to do | Command |
|---------------------|---------|
| Start dev server | `npm run dev` |
| Run tests | `npm test` |
| Run tests with watch | `npm run test:watch` |
| Build for production | `npm run build` |
| Preview production build | `npm run preview` |
| Sync to iOS | `npx cap sync ios` |
| Open Xcode | `npx cap open ios` |
| Lint | `npm run lint` |
| Check Capacitor health | `npx cap doctor` |

---

*Last updated: May 2026*
