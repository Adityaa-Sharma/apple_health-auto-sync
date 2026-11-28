# Writing step counts into Apple Health

Researched 2026-11-28 against Apple and Google documentation as published on that date (iOS 27 era).

Markers used below:

- no marker: stated by the linked source, which was read directly
- **[inferred]**: my conclusion from the linked sources; the source does not say it in so many words
- **[secondary]**: only a source that does not own the fact says so
- **[local]**: observed on a Mac running macOS 26.6.2 (build 25G83); not public documentation

## Answer

Yes, steps can be written into Apple Health, but only by software running on the iPhone (or iPad / Apple Watch). Apple has no cloud or REST API for Health: "The user's device stores all HealthKit data locally" ([Apple](https://developer.apple.com/documentation/healthkit/protecting-user-privacy)).
The routes are: your own app calling HealthKit, the built-in Shortcuts action **Log Health Sample** (which can take its value from a **Get Contents of URL** call), typing the number into the Health app, and third-party importer apps (HealthKit apps written by someone else).
For an unattended sync the two real options are a Shortcuts time-of-day automation (no Mac, no developer account) or your own app (full control, but a free developer account stops working every 7 days).
Google's comparable REST API (Google Fit) is closed to new sign-ups and supported only until the end of 2026.

## Routes

| Route | Unattended? | Needs Mac/Xcode? | Cost | Limits |
|---|---|---|---|---|
| Own app using HealthKit | Partly. The app may write in the background and while the phone is locked ([Apple](https://developer.apple.com/documentation/healthkit/protecting-user-privacy)), but something has to launch it: background refresh, whose timing the system does not guarantee ([Apple](https://developer.apple.com/documentation/backgroundtasks/bgtaskrequest/earliestbegindate)), or a Shortcuts automation running the app's intent | Yes | Free with a Personal Team, or 99 USD/year ([Apple](https://developer.apple.com/support/enrollment/)) | Free signing expires 7 days from issuance and needs a rebuild and reinstall ([Apple](https://developer.apple.com/help/account/basics/about-your-developer-account/)). One-time user consent per data type. App Store distribution brings guideline 5.1.3 into play |
| Shortcuts: Get Contents of URL, then Log Health Sample | Yes for the trigger: Time of Day automations can run without asking ([Apple](https://support.apple.com/guide/shortcuts/add-automations-apdfbdbd7123/ios)). Whether the Health write succeeds while the phone is locked is not documented | No | Free | Apple publishes no reference for the action. No control over metadata or source name **[inferred]**. Automations are per device. No OAuth 2 in Shortcuts ([Apple](https://support.apple.com/guide/shortcuts/api-limitations-apd891a6c84e/ios)) |
| Manual entry in Health (Add Data) | No | No | Free | One entry at a time, by hand ([Apple](https://support.apple.com/en-us/108779)) |
| Third-party importer apps (CSV / Health XML) | No: the listings describe opening a file by hand **[inferred]** | No | Free download; steps are a paid "Pro" feature in [Health CSV Importer](https://apps.apple.com/us/app/health-csv-importer/id1275959806) | Batch, file-based. Behaviour is the developer's claim; not tested |

## 1. HealthKit write path

What an app needs to write step samples:

1. **Capability and entitlement.** Add the HealthKit capability to the target in Xcode. Xcode then adds the [`com.apple.developer.healthkit` entitlement](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.healthkit) and enables HealthKit on the App ID ([Apple](https://developer.apple.com/documentation/xcode/configuring-healthkit-access)).
2. **Usage string.** [`NSHealthUpdateUsageDescription`](https://developer.apple.com/documentation/bundleresources/information-property-list/nshealthupdateusagedescription) is "required if your app uses APIs that update the user's health data". [`NSHealthShareUsageDescription`](https://developer.apple.com/documentation/bundleresources/information-property-list/nshealthshareusagedescription) is only for reading. Without the keys the app crashes when it requests authorization ([Apple](<https://developer.apple.com/documentation/healthkit/hkhealthstore/requestauthorization(toshare:read:)>)).
3. **Availability check.** Call [`HKHealthStore.isHealthDataAvailable()`](https://developer.apple.com/documentation/healthkit/setting-up-healthkit) before any other HealthKit call.
4. **Authorization.** Call [`requestAuthorization(toShare:read:)`](<https://developer.apple.com/documentation/healthkit/hkhealthstore/requestauthorization(toshare:read:)>) with the step count type in `toShare`. The system shows a permission sheet; each type has separate read and share permissions, and the user can change them later in Settings or Health ([Apple](https://developer.apple.com/documentation/healthkit/authorizing-access-to-health-data)).
5. **Save.** Build an `HKQuantitySample` of type [`stepCount`](https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/stepcount) (count units, cumulative) and pass it to [`HKHealthStore.save`](<https://developer.apple.com/documentation/healthkit/hkhealthstore/save(_:withcompletion:)-6fmtg>). Saving fails with `errorAuthorizationNotDetermined` if permission was never requested and `errorAuthorizationDenied` if it was refused ([Apple](<https://developer.apple.com/documentation/healthkit/hkhealthstore/save(_:withcompletion:)-6fmtg>)).

```swift
import HealthKit

let store = HKHealthStore()
let stepType = HKQuantityType(.stepCount)

/// Writes one step sample. `syncID` + `version` make re-runs replace instead of duplicate.
func writeSteps(_ count: Double, from start: Date, to end: Date,
                syncID: String, version: Int = 1) async throws {
    guard HKHealthStore.isHealthDataAvailable() else { return }   // false on Mac and iPadOS 16 or earlier
    try await store.requestAuthorization(toShare: [stepType], read: [])  // shows the sheet once
    guard store.authorizationStatus(for: stepType) == .sharingAuthorized else { return }

    let sample = HKQuantitySample(
        type: stepType,
        quantity: HKQuantity(unit: .count(), doubleValue: count),
        start: start, end: end,                                    // keep each sample to an hour or less
        metadata: [HKMetadataKeySyncIdentifier: syncID,
                   HKMetadataKeySyncVersion: version])
    try await store.save(sample)
}
```

**[local]** The snippet type-checks against the macOS 26 SDK with Swift 6.3.3. It has not been run on a device.

Notes that matter for a sync:

- **Sample size.** "For less intensive activity, like daily step counts, samples of an hour or less often work best", and "avoid saving samples that are 24 hours long or longer" ([Apple](https://developer.apple.com/documentation/healthkit/saving-data-to-healthkit)).
- **Idempotent re-runs.** When a sample is saved with [`HKMetadataKeySyncIdentifier`](https://developer.apple.com/documentation/healthkit/hkmetadatakeysyncidentifier), the system replaces an existing object that has the same identifier and a lower sync version.
- **Locked phone.** "your app can still write to the store, even when the phone is locked. HealthKit temporarily caches the data and saves it to the encrypted store as soon as the user unlocks the phone" ([Apple](https://developer.apple.com/documentation/healthkit/protecting-user-privacy)).
- **Getting launched without the user.** [`BGAppRefreshTask`](https://developer.apple.com/documentation/backgroundtasks/bgapprefreshtask) needs the `fetch` background mode, and "the system doesn't guarantee launching the task at the specified date" ([Apple](https://developer.apple.com/documentation/backgroundtasks/bgtaskrequest/earliestbegindate)). An [App Intent](https://developer.apple.com/documentation/appintents/appintent) is exposed to the Shortcuts app and, from iOS 26, can declare [`supportedModes`](https://developer.apple.com/documentation/appintents/appintent/supportedmodes) `.background` "to run the action entirely in the background". **[inferred]** A Shortcuts time-of-day automation that runs the app's intent gives a scheduled trigger with the app doing the write.
- **Limited authorization (new in iOS 27).** People can now grant an app "only a limited window of recent data"; this restricts "read access to a time window" ([Apple](https://developer.apple.com/documentation/healthkit/authorizing-access-to-health-data)), and the API that reports it is iOS 27.0+ ([Apple](<https://developer.apple.com/documentation/healthkit/hkhealthstore/getearliestauthorizedsampledate(for:completion:)>)). **[inferred]** It does not affect writing.

## 2. Server-side API, Mac, iPad

- **Where the data lives.** "The user's device stores all HealthKit data locally. For security, the device encrypts the HealthKit store when the user locks the device" ([Apple](https://developer.apple.com/documentation/healthkit/protecting-user-privacy)). "iPhone, Apple Watch, and visionOS each have their own HealthKit store. iPadOS 17 and later also has its own HealthKit store", and "HealthKit automatically syncs data between these devices" ([Apple](https://developer.apple.com/documentation/healthkit/about-the-healthkit-framework)).
- **No REST or cloud API.** **[inferred]** from absence: the [HealthKit documentation](https://developer.apple.com/documentation/healthkit) describes only an on-device framework, and the [HealthKit updates log](https://developer.apple.com/documentation/updates/healthkit) through June 2026 (workout zones, menopause types; June 2025: iOS workout sessions, medications) lists no web API.
- **External devices and servers.** "HealthKit supports only the direct import of data from Bluetooth LE heart rate monitors. All other devices need a companion app to collect and save the data to HealthKit" ([Apple](https://developer.apple.com/documentation/healthkit/hksource)).
- **iCloud.** Health data can be stored in iCloud with end-to-end encryption ([Apple](https://support.apple.com/guide/security/protecting-access-to-users-health-data-sec88be9900f/web)). **[inferred]** Apple documents no developer access to that copy.
- **macOS: no.** "While the HealthKit framework is available on iPadOS 16 and earlier and on MacOS 13 and later, these devices don't have a copy of the HealthKit store ... they can't read or write HealthKit data, and calls to `isHealthDataAvailable()` return false" ([Apple](https://developer.apple.com/documentation/healthkit/about-the-healthkit-framework)). **[local]** `HKHealthStore.isHealthDataAvailable()` printed `false` on macOS 26.6.2.
- **iPad: yes on iPadOS 17 or later** ([Apple](<https://developer.apple.com/documentation/healthkit/hkhealthstore/ishealthdataavailable()>)).

## 3. Free developer account (Personal Team)

- **HealthKit is allowed.** In Apple's [Supported capabilities (iOS)](https://developer.apple.com/help/account/reference/supported-capabilities-ios) table, the HealthKit row is ticked in all three columns: ADP, ADEP and "Apple Developer" (the free tier). Background modes is also ticked for the free tier. Push notifications is not, so a server cannot wake a free-tier app with a push **[inferred]**.
- **Expiry.** "Provisioning profiles that enable apps to be installed on a device will expire 7 days from issuance. You'll need to rebuild and reinstall your app to your device after expiration." Also: up to 10 App IDs (expire after 7 days), up to 3 devices, up to 3 apps per device ([Apple](https://developer.apple.com/help/account/basics/about-your-developer-account/)).
- **Paid.** "The Apple Developer Program annual fee is 99 USD" ([Apple](https://developer.apple.com/support/enrollment/)).

## 4. Shortcuts route

- **The action exists; Apple does not document it in detail.** The Shortcuts User Guide names it once: share actions "used for logging data, including Log Health Sample and Log Workout" ([Apple](https://support.apple.com/guide/shortcuts/share-actions-apdaf74d75a5/ios)). There is no per-action reference page.
- **Steps.** **[local]** The action's own description, read from the Shortcuts framework string table (`/System/Library/PrivateFrameworks/WorkflowKit.framework/Versions/A/Resources/Localizable.loctable`): "Adds a data point into the Health app. You can log anything that the Health app supports, including your weight, steps taken, running distance, caloric intake and more." **[secondary]** A [third-party write-up](https://github.com/MathieuMart/flexispot-motionx/blob/main/docs/apple-health.md) (iOS 26 interface) selects type "Steps".
- **Start and end date.** **[local]** The same string table defines four parameters for the action: Type, Value, Date ("The date and time of the data point. The current date will be used if you don't provide a date.") and End Date ("The date and time for the end of the data point. The current date will be used if you don't provide a date."). Both dates are marked optional. Whether End Date is offered for the Steps type specifically was not checked.
- **Value from a variable.** Apple's guide feeds the action from another action ("use Ask for Input with the Log Health Sample action", [Apple](https://support.apple.com/guide/shortcuts/about-actions-in-complicated-shortcuts-apd081d9d61f/ios)) and names "the Value in the Log Health Sample action" as a parameter that takes a variable ([Apple](https://support.apple.com/guide/shortcuts/use-the-ask-each-time-variable-apd8b28e2166/ios)).
- **Server decides the number.** Get Contents of URL "makes the API request" and supports GET, POST, PUT, PATCH and DELETE with a JSON, form or file body ([Apple](https://support.apple.com/guide/shortcuts/request-your-first-api-apd58d46713f/ios)). **[inferred]** Chaining its output into Log Health Sample's Value follows from the two points above; **[secondary]** the [third-party write-up](https://github.com/MathieuMart/flexispot-motionx/blob/main/docs/apple-health.md) does exactly that. Limit: "OAuth 2 ... is currently not supported" ([Apple](https://support.apple.com/guide/shortcuts/api-limitations-apd891a6c84e/ios)).
- **Running without a prompt.** iOS 27: automations are added to a shortcut (Edit, then Automation), and to run without asking you "Tap Privacy then enable Allow Running When Locked", after which "The automation will not notify you when it's triggered." Time of Day is on the list of automations that "can be run automatically", with the note "You also may need to set individual actions to run automatically" ([Apple](https://support.apple.com/guide/shortcuts/add-automations-apdfbdbd7123/ios)). iOS 26 and iOS 18 guides word it as "Turn off Ask Before Running, then tap Don't Ask" ([Apple](https://support.apple.com/guide/shortcuts/enable-or-disable-a-personal-automation-apd602971e63/9.0/ios/26)).
- **Per device.** "Automation shortcuts are specific to a device. The automation will be backed up to iCloud but will sync to other devices with the automation disabled" ([Apple](https://support.apple.com/guide/shortcuts/intro-to-automation-shortcuts-apd690170742/ios)).
- **First run needs a tap.** The first run shows a Privacy dialog; choosing Always Allow stops later prompts ([Apple](https://support.apple.com/guide/shortcuts/adjust-privacy-settings-apd961a4fc65/ios)).
- **Locked phone.** Apple's public wording covers the store, not the Shortcuts action: Health data is in Data Protection class Protected Unless Open, and "Access to the data is relinquished 10 minutes after the device locks"; records generated while locked go to temporary journal files that are merged on unlock ([Apple](https://support.apple.com/guide/security/protecting-access-to-users-health-data-sec88be9900f/web)). The consumer wording is "it's encrypted with your passcode when you lock your iPhone" ([Apple](https://support.apple.com/en-us/108779)). **[secondary]** The [third-party write-up](https://github.com/MathieuMart/flexispot-motionx/blob/main/docs/apple-health.md) says the iPhone "must be unlocked when it runs". **[local]** The Shortcuts framework contains a generic error string, "This action requires your device to be unlocked.", but nothing ties it to Log Health Sample.

## 5. Manual entry

Apple's steps: open Health, Browse, "Tap a category, like Activity, then tap a subcategory, like Steps", "Tap the Add Data button in the upper corner", "Enter the date, time, and data for that activity" ([Apple](https://support.apple.com/en-us/108779)). The iPhone User Guide has the same path: "Manually enter data: Tap Add Data" ([Apple](https://support.apple.com/guide/iphone/view-your-health-data-iphe3d379c32/ios)). Manually entered records can be deleted from Show All Data ([Apple](https://support.apple.com/en-us/108779)).

## 6. Import

- **Health exports but does not import.** Apple documents "Export All Health Data" in XML format ([Apple](https://support.apple.com/guide/iphone/share-your-health-data-iph5ede58c3d/ios)). **[inferred]** from absence: the Health chapter of the iPhone User Guide has no import topic; the inbound paths it lists are Apple devices, apps and connected devices, manual entry, and health records downloaded from healthcare providers ([Apple](https://support.apple.com/guide/iphone/intro-to-health-data-iphbb8259c61/ios)).
- **Third-party apps do it through HealthKit.** [Health Data Importer](https://apps.apple.com/us/app/health-data-importer/id1158733998) "integrates with the HealthKit framework and Health.app to import your Health XML exports" and says it cannot import "Activity Summaries, Stand Hours, Exercise Time, and Nike Fuel data (these are API limitations)". [Health CSV Importer](https://apps.apple.com/us/app/health-csv-importer/id1275959806), same developer, imports CSV or TSV and lists steps under Pro features. These are the developer's own claims; neither app was tested.

## 7. Caveats on written data

**Manually-entered flag**

- [`HKMetadataKeyWasUserEntered`](https://developer.apple.com/documentation/healthkit/hkmetadatakeywasuserentered): "Set this key's value to true if the sample was entered by the user; otherwise, set it to false."
- A reading app can filter on it with [`HKQuery.predicateForObjects(withMetadataKey:operatorType:value:)`](<https://developer.apple.com/documentation/healthkit/hkquery/predicateforobjects(withmetadatakey:operatortype:value:)>), which "matches objects based on the provided metadata key, value, and operator". **[inferred]** For example `predicateForObjects(withMetadataKey: HKMetadataKeyWasUserEntered, operatorType: .notEqualTo, value: true)`.
- App-written samples: metadata is whatever the app passes to the sample initializer ([Apple](<https://developer.apple.com/documentation/healthkit/hkquantitysample/init(type:quantity:start:end:metadata:)>)), so the flag is present only if the app sets it **[inferred]**.
- Health app manual entry and Shortcuts-logged samples: Apple's documentation does not say whether either sets the flag. See Not verified.

**Source attribution**

- Saving "sets the object's `sourceRevision` property to a `HKSourceRevision` instance representing the saving app" ([Apple](<https://developer.apple.com/documentation/healthkit/hkhealthstore/save(_:withcompletion:)-6fmtg>)). Stored records carry "an app identifier that identifies which app stored the record" ([Apple](https://support.apple.com/guide/security/protecting-access-to-users-health-data-sec88be9900f/web)).
- An app appears in Health's Sources tab after it prompts for authorization ([Apple](https://developer.apple.com/documentation/healthkit/authorizing-access-to-health-data)).

**Overlap with iPhone and Watch steps**

- "By default, Health prioritizes data in this order: Health data that you enter manually. Data from your iPhone, iPad, and Apple Watch. Data from apps and Bluetooth devices." The same article also says "New apps or devices that you add are listed at the top automatically, above your iPhone or iPad", and "If multiple sources contribute the same data type, the data source at the top will take priority over others." The order is editable under Data Sources & Access ([Apple](https://support.apple.com/en-us/108779)).
- For apps reading via the API: statistics queries "automatically merge the data from all of your data sources before performing the calculations" unless `separateBySource` is set ([Apple](https://developer.apple.com/documentation/healthkit/hkstatistics)).
- **[inferred]** Because one source "takes priority" rather than all being summed, steps written for a time window the iPhone or Watch already covered should not simply add to the day's total; which source wins depends on the order above. Steps written for a window with no other data should add. Apple does not document the time granularity of this merge.

**Activity rings and Fitness**

- The rings are not step counters: "The red Move ring shows how many active calories you've burned", Exercise is "minutes of brisk activity", Stand is hours in which you stood and moved ([Apple](https://support.apple.com/guide/iphone/see-your-activity-summary-iph4c34a8a95/ios)).
- On an iPhone without a Watch, "motion sensors track your steps, distance, and flights climbed to estimate active calories burned. Any workouts you complete in compatible third-party apps also contribute to the progress shown on your Activity rings" ([Apple](https://support.apple.com/guide/iphone/see-your-activity-summary-iph4c34a8a95/ios)). Apple names motion sensors and third-party workouts as inputs, not third-party step samples.
- Activity summaries cannot be written: "you can't save `HKActivitySummary` objects to the store" ([Apple](https://developer.apple.com/documentation/healthkit/hkactivitysummary)).

**App Store Review Guideline 5.1.3**

- Section 5.1.3 "Health and Health Research", point (ii), guidelines last updated October 16, 2026: "Apps must not write false or inaccurate data into HealthKit or any other medical research or health management apps, and may not store personal health information in iCloud." ([Apple](https://developer.apple.com/app-store/review/guidelines/#health-and-health-research))
- Scope: the guidelines govern apps submitted to App Review. 5.1.3 is tagged "ASR & NR", and "Guidelines that include [ASR & NR] apply to Notarization for iOS and iPadOS apps", so it also covers alternative distribution ([Apple](https://developer.apple.com/app-store/review/guidelines/)). **[inferred]** A build installed on your own phone from Xcode, or a shortcut, goes through neither review.
- Related: guideline 2.5.1 says "HealthKit should be used for health and fitness purposes and integrate with the Health app" ([Apple](https://developer.apple.com/app-store/review/guidelines/)).

## 8. Google comparison

- **Google Fit.** "The Google Fit APIs, including the Google Fit REST API, will be deprecated in 2026. As of May 1, 2024, developers cannot sign up to use these APIs" ([Google](https://developers.google.com/fit)). "The Google Fit API (including the REST API) will only be supported until the end of 2026" ([Google](https://developer.android.com/health-and-fitness/health-connect/migration/fit), last updated 2026-09-10).
- **Health Connect** is the on-device replacement on Android: "Device-centric (on-device)", "No OAuth required (on-device permissions)" ([Google](https://developer.android.com/health-and-fitness/health-connect/migration/fit)); it "provides an API for reading and writing the user's health and fitness data" ([Google](https://developer.android.com/health-and-fitness/health-connect/migration/fit/faq)).
- **Google Health API** is the cloud replacement: recommended "for cloud-based integrations", the stated path for the Fit History API ([Google](https://developer.android.com/health-and-fitness/health-connect/migration/fit)). It is "the next generation of the Fitbit Web API" on OAuth 2.0 and "will also support write capabilities for all types" ([Google](https://developers.google.com/health)), with data "tied to their Google Account instead of their device" ([Google](https://developer.android.com/health-and-fitness/health-connect/migration/fit/faq)).
- Google's own pages disagree on one point: the FAQ (last updated 2026-08-21) says "There is no alternative to the Fit REST API", then lists the Google Health API as an option ([Google](https://developer.android.com/health-and-fitness/health-connect/migration/fit/faq)).

## Not verified

- **Log Health Sample on a locked iPhone.** No Apple source says whether the action succeeds from an automation while the phone is locked. The "must be unlocked" claim rests on the [third-party write-up](https://github.com/MathieuMart/flexispot-motionx/blob/main/docs/apple-health.md) alone. A Reddit thread on the same question turned up in search but could not be opened. Needs a test on a real iPhone.
- **Log Health Sample details.** The Steps type, the Date and End Date parameters and the description come from the Shortcuts string table on macOS 26.6.2, not from public documentation, and the action was not run (a Mac has no Health store). iOS 27 may differ.
- **Manually-entered flag on Health app entries.** Widely assumed that Add Data sets `HKMetadataKeyWasUserEntered`; no Apple document read here says so.
- **Manually-entered flag on Shortcuts-logged samples.** Unknown.
- **Source name of Shortcuts-logged samples.** Presumably "Shortcuts"; not confirmed.
- **Overlap arithmetic.** Apple documents source priority, not how overlapping step samples are compared in time. The "does not add for the same window" conclusion is an inference.
- **Rings.** No Apple source says whether third-party step samples change the Move ring on an iPhone without a Watch.
- **Importer apps.** Not tested; whether any of them can run on a schedule was not established.
- **File import into Health.** A developer-forum search snippet mentioned "Open the document's share sheet and select Health". The thread could not be found, so what that imports is unknown. Nothing in Apple's guides describes importing step data from a file.
- **Developer agreements.** The Apple Developer Agreement and the Apple Developer Program License Agreement may carry their own HealthKit terms that apply outside App Review. Not read.
- **Paid-team profile lifetime** and whether a Personal Team rebuild keeps the app's Health permission were not checked.
- **Google Health API write support for steps today.** Google's page says write support "will" come; current availability was not checked.
