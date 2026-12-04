# DarkGuard browser extension (Chrome / Edge)

Sends the product page **you are viewing** (its text and a screenshot of the visible area) to your DarkGuard
workspace for a Quick Check. Works on any site, including Amazon, Flipkart and Meesho, because the page is opened
by you in your own browser. Nothing is sent until you click **Check with DarkGuard**.

## Install (1 minute)

1. In DarkGuard: **Quick Check → Browser extension → Download extension**, and unzip it.
2. Chrome: open `chrome://extensions` (Edge: `edge://extensions`), switch on **Developer mode**, click
   **Load unpacked**, choose the unzipped `darkguard-extension` folder. Pin the extension.
3. In DarkGuard click **Create setup code**, copy it, click the extension icon and paste it.

## Use

Open a product page → click the DarkGuard icon → tick the confirmation → **Check with DarkGuard**. The result opens
in a new tab: product details found on the page (with quotes), missing mandatory declarations, label checks,
dark patterns, and the screenshot as hashed evidence.

The setup code holds an organization API key (scopes `scan.start`, `finding.view`). Revoke it any time in
**Users & Access → API keys**.
