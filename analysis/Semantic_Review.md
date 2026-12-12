# EPS Analysis Logic Review

- P1 separates verified receipt from local persistence. An unconfirmed save is reconciled using the same funding attempt.
- A1 checks the evidence revision when saving the decision and reserving the payout. The Admin sees the settlement status after dispatch.
- B3 dispatches funding through the payment boundary. P1 verifies a callback or status reply for the original attempt. The A5 retry sequence shows the Admin the current status and linked attempt reference when available. P2/P3 classify duplicates, stale results and conflicting finals before applying changes and send one callback reply.
- U3 separates local logout from server revocation. U4 refresh and Merchant polling repeat authorization and return a new result. A2 carries the change reason and reviewed policy version.
- The general and focused account diagrams use the same actor definitions. Guest registers and existing accounts log in. The general diagram shows the open dispute and pending refund proposal as preconditions for U6 and U8, respectively.

The full report has 224 pages. Analysis has 99 pages with 22 use cases and 86 figures. The editable board has 87 views, including 57 sequence views for 24 logical sequences.

The scope separates self-registration from provisioned Admin accounts. The sequential plan spans 21 weeks, or 16 if frontend development fully overlaps backend development. An escrow starts with zero payment attempts. The first attempt is created at B3. An open dispute leaves the underlying escrow state unchanged. Audit event IDs use Long in the class model and bigint in PostgreSQL.

The native sequence audit found no errors or intersecting message labels. It flags three close message-row pairs on the compact B3 main view. The printed B3 business text measures 9.103 pt. The validation covers the editable diagrams and compiled reports.
