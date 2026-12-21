CREATE TABLE `accounts`(
    `account_id` CHAR(36) NOT NULL,
    `login_identifier` TEXT NOT NULL,
    `display_name` TEXT NOT NULL,
    `password_hash` TEXT NOT NULL,
    `role` TEXT NOT NULL DEFAULT 'ORDINARY or ADMIN',
    `active` BOOLEAN NOT NULL,
    `mfa_enrolled` BOOLEAN NOT NULL,
    `mfa_secret` TEXT NOT NULL,
    `enrollment_ref` TEXT NULL COMMENT 'null when no enrollment is pending',
    `enrollment_expires_at` TIMESTAMP NULL COMMENT 'null when none is pending',
    `failed_login_count` INT NOT NULL,
    `locked_until` TIMESTAMP NULL COMMENT 'null when not locked',
    `payout_account_ref` TEXT NOT NULL,
    `created_at` TIMESTAMP NOT NULL,
    `updated_at` TIMESTAMP NOT NULL,
    PRIMARY KEY(`account_id`)
);
ALTER TABLE
    `accounts` ADD UNIQUE `accounts_login_identifier_unique`(`login_identifier`);
CREATE TABLE `sessions`(
    `session_id` CHAR(36) NOT NULL,
    `account_id` CHAR(36) NOT NULL,
    `token_hash` TEXT NOT NULL,
    `created_at` TIMESTAMP NOT NULL,
    `expires_at` TIMESTAMP NOT NULL,
    `revoked_at` TIMESTAMP NULL COMMENT 'null while the session has not been revoked.',
    PRIMARY KEY(`session_id`)
);
ALTER TABLE
    `sessions` ADD UNIQUE `sessions_token_hash_unique`(`token_hash`);
CREATE TABLE `merchant_clients`(
    `merchant_client_id` CHAR(36) NOT NULL,
    `client_id` TEXT NOT NULL,
    `secret_hash` TEXT NOT NULL,
    `name` TEXT NOT NULL,
    `bound_seller_id` CHAR(36) NOT NULL,
    `active` BOOLEAN NOT NULL,
    `failed_auth_count` INT NOT NULL,
    `blocked_until` TIMESTAMP NULL COMMENT 'null when not blocked',
    `created_at` TIMESTAMP NOT NULL,
    PRIMARY KEY(`merchant_client_id`)
);
ALTER TABLE
    `merchant_clients` ADD UNIQUE `merchant_clients_client_id_unique`(`client_id`);
CREATE TABLE `policy_versions`(
    `policy_version_id` CHAR(36) NOT NULL,
    `version_number` INT NOT NULL AUTO_INCREMENT,
    `goods_evidence_required` BOOLEAN NOT NULL,
    `services_evidence_required` BOOLEAN NOT NULL,
    `change_reason` TEXT NOT NULL,
    `created_by` CHAR(36) NULL COMMENT 'Admin account that published the version; null for the initial version',
    `published_at` TIMESTAMP NOT NULL,
    PRIMARY KEY(`policy_version_id`)
);
CREATE TABLE `escrows`(
    `escrow_id` CHAR(36) NOT NULL,
    `reference` TEXT NOT NULL,
    `buyer_id` CHAR(36) NOT NULL,
    `seller_id` CHAR(36) NOT NULL,
    `merchant_client_id` CHAR(36) NOT NULL,
    `transaction_type` TEXT NOT NULL DEFAULT 'GOODS or SERVICES',
    `amount_vnd` BIGINT NOT NULL,
    `policy_version_id` CHAR(36) NOT NULL,
    `goods_evidence_required` BOOLEAN NOT NULL,
    `services_evidence_required` BOOLEAN NOT NULL,
    `seller_destination_ref` TEXT NOT NULL,
    `funding_provider` TEXT NOT NULL DEFAULT 'BANK or GATEWAY',
    `funding_source_ref` TEXT NOT NULL,
    `status` TEXT NOT NULL,
    `cancel_reason` TEXT NULL DEFAULT 'SELLER_REJECTED or CANCALLED',
    `cancelled_by` TEXT NULL DEFAULT 'BUYER or SELLER' COMMENT 'null unless CANCELLED.',
    `version` INT NOT NULL,
    `created_at` TIMESTAMP NOT NULL,
    `held_at` TIMESTAMP NULL,
    `delivered_at` TIMESTAMP NULL,
    `closed_at` TIMESTAMP NULL,
    `updated_at` TIMESTAMP NOT NULL,
    `terms_deliverable` TEXT NOT NULL,
    `terms_acceptance_criteria` TEXT NOT NULL,
    `terms_locked` BOOLEAN NOT NULL,
    `terms_locked_at` TIMESTAMP NULL COMMENT 'Time the terms were locked; null before',
    PRIMARY KEY(`escrow_id`)
);
ALTER TABLE
    `escrows` ADD UNIQUE `escrows_reference_unique`(`reference`);
ALTER TABLE
    `escrows` ADD UNIQUE `escrows_funding_provider_unique`(`funding_provider`);
ALTER TABLE
    `escrows` ADD UNIQUE `escrows_funding_source_ref_unique`(`funding_source_ref`);
CREATE TABLE `deliveries`(
    `delivery_id` CHAR(36) NOT NULL,
    `escrow_id` CHAR(36) NOT NULL,
    `recorded_by` CHAR(36) NOT NULL,
    `completion_note` TEXT NOT NULL,
    `evidence_ref` TEXT NULL COMMENT 'null when no evidence was attached',
    `recorded_at` TIMESTAMP NOT NULL,
    PRIMARY KEY(`delivery_id`)
);
CREATE TABLE `refund_proposals`(
    `proposal_id` CHAR(36) NOT NULL,
    `escrow_id` CHAR(36) NOT NULL,
    `proposer_id` CHAR(36) NOT NULL,
    `proposer_role` TEXT NOT NULL DEFAULT 'BUYER or SELLER',
    `reason` TEXT NOT NULL,
    `status` TEXT NOT NULL DEFAULT 'PENDING, WITHDRAWN, APPROVED, REJECTED or INVALIDATED',
    `responder_id` CHAR(36) NULL COMMENT 'Counterpart who accepted or rejected; null until then; never equal to proposerId.',
    `responded_at` TIMESTAMP NULL COMMENT 'null while PENDING',
    `created_at` TIMESTAMP NOT NULL,
    PRIMARY KEY(`proposal_id`)
);
CREATE TABLE `disputes`(
    `dispute_id` CHAR(36) NOT NULL,
    `escrow_id` CHAR(36) NOT NULL,
    `opened_by` CHAR(36) NOT NULL,
    `opener_role` TEXT NOT NULL DEFAULT 'BUYER or SELLER',
    `reason` TEXT NOT NULL,
    `status` TEXT NOT NULL DEFAULT 'OPEN or RESOLVED',
    `latest_revision` INT NOT NULL,
    `admin_decision` TEXT NULL,
    `decision_reason` TEXT NULL,
    `decided_by` CHAR(36) NULL,
    `reviewed_revision` INT NULL,
    `opened_at` TIMESTAMP NOT NULL,
    `resolved_at` TIMESTAMP NULL,
    PRIMARY KEY(`dispute_id`)
);
CREATE TABLE `dispute_evidences`(
    `evidence_id` CHAR(36) NOT NULL,
    `dispute_id` CHAR(36) NOT NULL,
    `author_id` CHAR(36) NOT NULL,
    `author_role` TEXT NOT NULL DEFAULT 'BUYER or SELLER',
    `statement` TEXT NOT NULL,
    `evidence_ref` TEXT NULL COMMENT 'null when none',
    `revision` INT NOT NULL AUTO_INCREMENT,
    `submitted_at` TIMESTAMP NOT NULL,
    PRIMARY KEY(`evidence_id`)
);
CREATE TABLE `payment_attempts`(
    `attempt_id` CHAR(36) NOT NULL,
    `reference` TEXT NOT NULL,
    `escrow_id` CHAR(36) NOT NULL,
    `direction` TEXT NOT NULL DEFAULT 'FUND, RELEASE or REFUND',
    `provider` TEXT NOT NULL DEFAULT 'BANK or GATEWAY',
    `amount_vnd` BIGINT NOT NULL,
    `counterparty_ref` TEXT NULL COMMENT 'null for a Gateway funding',
    `status` TEXT NOT NULL DEFAULT 'PENDING, UNKNOWN, SUCCEEDED or FAILED',
    `provider_ref` TEXT NULL COMMENT 'null before',
    `confirmed_source_ref` TEXT NULL,
    `retry_of_attempt_id` CHAR(36) NULL COMMENT 'Failed attempt this one retries; null for an original attempt.',
    `retry_reason` TEXT NULL,
    `initiated_by` CHAR(36) NULL COMMENT 'Account that triggered the attempt; null when the system did',
    `last_provider_message_id` TEXT NULL,
    `discrepancy_flag` BOOLEAN NOT NULL,
    `failure_code` TEXT NULL COMMENT 'Provider\'s failure code for a FAILED attempt; null otherwise',
    `created_at` TIMESTAMP NOT NULL,
    `dispatched_at` TIMESTAMP NULL COMMENT 'Time the instruction was sent; null before',
    `finalized_at` TIMESTAMP NULL COMMENT 'Time SUCCEEDED or FAILED was recorded; null while not final',
    PRIMARY KEY(`attempt_id`)
);
ALTER TABLE
    `payment_attempts` ADD UNIQUE `payment_attempts_reference_unique`(`reference`);
ALTER TABLE
    `payment_attempts` ADD UNIQUE `payment_attempts_retry_of_attempt_id_unique`(`retry_of_attempt_id`);
CREATE TABLE `audit_trails`(
    `event_id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    `occurred_at` TIMESTAMP NOT NULL,
    `actor_type` TEXT NOT NULL DEFAULT 'GUEST, ORDINARY, ADMIN, MERCHANT_CLIENT, PROVIDER or SYSTEM',
    `actor_id` TEXT NULL,
    `action` TEXT NOT NULL COMMENT 'Event type',
    `target_type` TEXT NOT NULL,
    `target_id` TEXT NOT NULL,
    `escrow_id` CHAR(36) NULL,
    `previous_state` TEXT NULL,
    `new_state` TEXT NULL,
    `reason` TEXT NULL,
    `correlation_id` TEXT NOT NULL,
    `details` TEXT NOT NULL
);
ALTER TABLE
    `payment_attempts` ADD CONSTRAINT `payment_attempts_escrow_id_foreign` FOREIGN KEY(`escrow_id`) REFERENCES `escrows`(`escrow_id`);
ALTER TABLE
    `escrows` ADD CONSTRAINT `escrows_merchant_client_id_foreign` FOREIGN KEY(`merchant_client_id`) REFERENCES `merchant_clients`(`merchant_client_id`);
ALTER TABLE
    `escrows` ADD CONSTRAINT `escrows_buyer_id_foreign` FOREIGN KEY(`buyer_id`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `policy_versions` ADD CONSTRAINT `policy_versions_created_by_foreign` FOREIGN KEY(`created_by`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `sessions` ADD CONSTRAINT `sessions_account_id_foreign` FOREIGN KEY(`account_id`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `refund_proposals` ADD CONSTRAINT `refund_proposals_escrow_id_foreign` FOREIGN KEY(`escrow_id`) REFERENCES `escrows`(`escrow_id`);
ALTER TABLE
    `payment_attempts` ADD CONSTRAINT `payment_attempts_initiated_by_foreign` FOREIGN KEY(`initiated_by`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `disputes` ADD CONSTRAINT `disputes_decided_by_foreign` FOREIGN KEY(`decided_by`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `dispute_evidences` ADD CONSTRAINT `dispute_evidences_dispute_id_foreign` FOREIGN KEY(`dispute_id`) REFERENCES `disputes`(`dispute_id`);
ALTER TABLE
    `refund_proposals` ADD CONSTRAINT `refund_proposals_proposer_id_foreign` FOREIGN KEY(`proposer_id`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `merchant_clients` ADD CONSTRAINT `merchant_clients_bound_seller_id_foreign` FOREIGN KEY(`bound_seller_id`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `escrows` ADD CONSTRAINT `escrows_seller_id_foreign` FOREIGN KEY(`seller_id`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `deliveries` ADD CONSTRAINT `deliveries_recorded_by_foreign` FOREIGN KEY(`recorded_by`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `audit_trails` ADD CONSTRAINT `audit_trails_escrow_id_foreign` FOREIGN KEY(`escrow_id`) REFERENCES `escrows`(`escrow_id`);
ALTER TABLE
    `dispute_evidences` ADD CONSTRAINT `dispute_evidences_author_id_foreign` FOREIGN KEY(`author_id`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `escrows` ADD CONSTRAINT `escrows_policy_version_id_foreign` FOREIGN KEY(`policy_version_id`) REFERENCES `policy_versions`(`policy_version_id`);
ALTER TABLE
    `escrows` ADD CONSTRAINT `escrows_escrow_id_foreign` FOREIGN KEY(`escrow_id`) REFERENCES `disputes`(`escrow_id`);
ALTER TABLE
    `payment_attempts` ADD CONSTRAINT `payment_attempts_retry_of_attempt_id_foreign` FOREIGN KEY(`retry_of_attempt_id`) REFERENCES `payment_attempts`(`attempt_id`);
ALTER TABLE
    `disputes` ADD CONSTRAINT `disputes_opened_by_foreign` FOREIGN KEY(`opened_by`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `refund_proposals` ADD CONSTRAINT `refund_proposals_responder_id_foreign` FOREIGN KEY(`responder_id`) REFERENCES `accounts`(`account_id`);
ALTER TABLE
    `escrows` ADD CONSTRAINT `escrows_escrow_id_foreign` FOREIGN KEY(`escrow_id`) REFERENCES `deliveries`(`escrow_id`);