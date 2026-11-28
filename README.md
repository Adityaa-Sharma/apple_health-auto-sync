# Apple Health step push

Push a step count from a computer; an iPhone shortcut picks it up and logs it into Apple Health. Each phone has its own waiting total, and phones can be anywhere with an internet connection.

Apple has no web API for Health, so each phone does the final write itself. Background and sources: [docs/apple-health-write-steps.md](docs/apple-health-write-steps.md).

## Add Steps: each person picks their own number

The simplest option needs no server and no setup per person. Build it once:

```sh
python3 make_shortcut.py --ask
```

This writes `shortcuts/Add Steps.shortcut`. It asks "How many steps?" and logs the answer into Health. It contains nothing secret, so it can go to anyone: send the file, or share it from the phone as an iCloud link.

To build it by hand instead, make a new shortcut called *Add Steps* with:

1. **Ask for Input**: Input *Number*, prompt `How many steps?`
2. **If**: *Provided Input* is greater than `0`.
3. Inside the If, **Log Health Sample**: Type *Steps*, Value *Provided Input*.

The rest of this README is the other option, where you push numbers to each phone.

## The parts

- **`worker/`**: a Cloudflare Worker that holds a waiting total per phone.
- **`push.py`**: adds steps to one phone's total. Needs the admin token.
- **`make_shortcut.py`**: builds one phone's shortcut file, with that phone's own secret address inside.
- **`cloud.py`**: the Worker's address and the token handling the two commands share.

## Push steps

```sh
python3 push.py my-phone 500
```

A phone name is a label you choose: 1 to 32 lowercase letters, digits or dashes. It exists as soon as you use it. Pushes add up until that phone collects them. The reply is the total waiting.

## Add a phone

```sh
python3 make_shortcut.py my-phone
```

This writes `shortcuts/my-phone/Push Steps.shortcut`. On the phone the shortcut is simply called *Push Steps*; the phone name appears only inside its address. Send the file to that phone (AirDrop, Messages, WhatsApp, Mail) and tap **Add Shortcut**. Then open it once and check three things:

- Log Health Sample shows Type *Steps* and Value *Numbers*.
- The first Get Contents of URL has Method *GET*.
- The last Get Contents of URL has Method *POST*.

Run it once by hand and allow Health access for Steps. From then on, running the shortcut logs whatever is waiting for that phone.

Building the file needs a Mac: signing goes through Apple with the iCloud account on that Mac.

## Security

- **Pushing needs the admin token**, sent as a Bearer header. It lives in `.admin_token` on the Mac (not in git) and in the Worker as the secret `ADMIN_TOKEN`. Until that secret is set, the Worker refuses every request.
- **Each phone has its own token**, derived from the admin token and the phone's name. It can read and clear that phone's total only. It cannot push, and it does not work for another phone.
- **Plain HTTP is refused**, so tokens only travel encrypted.
- **A shortcut file is a key.** Whoever holds one can see and clear that one phone's waiting steps, so send each file only to the person it is for.
- **Revoking is all or nothing.** Delete `.admin_token`, run a push to create a new one, upload it with `wrangler secret put`, and rebuild every shortcut. There is no way to cut off one phone alone.

## Deploy

```sh
python3 -c "import cloud; cloud.admin_token()"   # creates .admin_token if missing
cd worker
npm install
export CLOUDFLARE_API_TOKEN=... CLOUDFLARE_ACCOUNT_ID=...
npx wrangler deploy
npx wrangler secret put ADMIN_TOKEN < ../.admin_token
```

Then save the address `wrangler deploy` printed, for `push.py` and `make_shortcut.py` to use. It stays out of git:

```sh
echo "https://health-steps.<your-subdomain>.workers.dev" > .worker_url
```

## Without Cloudflare

`server.py` is the same queue for one phone on the same Wi-Fi as the Mac. Run `python3 server.py`; it prints the two addresses to put in a shortcut built by hand:

1. **Get Contents of URL**: the "Shortcut fetches" address.
2. **Get Numbers from Input**: input is *Contents of URL*.
3. **If**: *Numbers* is greater than `0`.
4. Inside the If, **Log Health Sample**: Type *Steps*, Value *Numbers*.
5. Inside the If, below that, **Get Contents of URL**: the "Shortcut confirms" address, with Method set to *POST*.

## Limits

- The generated shortcut logged steps on an iPhone on 2026-11-28 against the local server, run by hand with the phone unlocked. Against the Worker it has only been exercised from the Mac so far.
- A Time of Day automation has not been tried, and whether the Health write works while the iPhone is locked is undocumented. If the write fails, the steps stay waiting.
- If a phone logs the steps but its confirm request fails, the next run logs them again.
- All steps are logged at the moment the shortcut runs, not when they were pushed.
- The shortcut file's format follows other people's exported shortcuts, not Apple documentation.

## Tests

```sh
(cd worker && npm install)   # once
python3 -m unittest -v
```

The Worker tests run it locally in Cloudflare's own runtime; nothing is deployed.
