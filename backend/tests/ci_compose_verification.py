"""Compose migration/health collector; captured raw output never leaves the runner.

No application import, uploader, cleanup controller or generic reporter framework.
Physical hosted VM disposal is platform behavior, not a certified deletion ledger.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

REPOSITORY = "ArtheosClub/Bizzi_Project"
TABLES = ('agent_configurations',
 'agent_definitions',
 'audit_records',
 'business_request_idempotency',
 'context_packages',
 'decisions',
 'enterprise_objects',
 'events',
 'models',
 'provider_dispatch_fences',
 'providers',
 'result_reviews',
 'results',
 'runtime_conclusion_idempotency',
 'runtime_conclusion_transitions',
 'runtime_output_handoffs',
 'runtime_sessions',
 'runtime_start_idempotency',
 'runtime_start_transitions',
 'spend_months',
 'spend_reservations',
 'task_outcome_records',
 'tasks',
 'users',
 'workspace_memberships',
 'workspace_provider_configurations',
 'workspaces')
MIGRATION_REVISION = "wp23_02"
SCHEMA_SHA256 = "c4b166769b9b038f8612a9521c88673f44cc38508fff6e34e76d97b16b43db74"
EXPECTED_SCHEMA = {'columns': [['agent_configurations', 'id', 'uuid'],
             ['agent_configurations', 'workspace_id', 'uuid'],
             ['agent_configurations', 'agent_definition_id', 'uuid'],
             ['agent_configurations', 'model_id', 'uuid'],
             ['agent_definitions', 'id', 'uuid'],
             ['agent_definitions', 'workspace_id', 'uuid'],
             ['agent_definitions', 'phase', 'character varying'],
             ['agent_definitions', 'owner_id', 'uuid'],
             ['agent_definitions', 'created_at', 'timestamp with time zone'],
             ['agent_definitions', 'updated_at', 'timestamp with time zone'],
             ['alembic_version', 'version_num', 'character varying'],
             ['audit_records', 'id', 'uuid'],
             ['audit_records', 'workspace_id', 'uuid'],
             ['audit_records', 'action', 'character varying'],
             ['audit_records', 'content', 'jsonb'],
             ['audit_records', 'subject_workspace_id', 'uuid'],
             ['audit_records', 'subject_enterprise_object_id', 'uuid'],
             ['audit_records', 'subject_user_id', 'uuid'],
             ['audit_records', 'subject_workspace_membership_id', 'uuid'],
             ['audit_records', 'subject_task_id', 'uuid'],
             ['audit_records', 'created_at', 'timestamp with time zone'],
             ['audit_records', 'actor_id', 'uuid'],
             ['audit_records', 'membership_id', 'uuid'],
             ['audit_records', 'subject_agent_definition_id', 'uuid'],
             ['audit_records', 'subject_runtime_session_id', 'uuid'],
             ['audit_records', 'subject_context_package_id', 'uuid'],
             ['audit_records', 'service_principal', 'character varying'],
             ['audit_records', 'service_origin', 'character varying'],
             ['audit_records', 'authority_basis', 'character varying'],
             ['audit_records', 'subject_result_id', 'uuid'],
             ['audit_records', 'subject_result_review_id', 'uuid'],
             ['audit_records', 'subject_decision_id', 'uuid'],
             ['audit_records', 'subject_provider_id', 'uuid'],
             ['audit_records', 'subject_model_id', 'uuid'],
             ['audit_records', 'subject_workspace_provider_configuration_id', 'uuid'],
             ['audit_records', 'subject_agent_configuration_id', 'uuid'],
             ['business_request_idempotency', 'id', 'uuid'],
             ['business_request_idempotency', 'workspace_id', 'uuid'],
             ['business_request_idempotency', 'requester_id', 'uuid'],
             ['business_request_idempotency', 'membership_id', 'uuid'],
             ['business_request_idempotency', 'request_key', 'character varying'],
             ['business_request_idempotency', 'material_sha256', 'character'],
             ['business_request_idempotency', 'task_id', 'uuid'],
             ['business_request_idempotency', 'enterprise_object_id', 'uuid'],
             ['business_request_idempotency', 'created_at', 'timestamp with time zone'],
             ['context_packages', 'id', 'uuid'],
             ['context_packages', 'workspace_id', 'uuid'],
             ['context_packages', 'task_id', 'uuid'],
             ['context_packages', 'source_id', 'uuid'],
             ['context_packages', 'format_version', 'character varying'],
             ['context_packages', 'content', 'jsonb'],
             ['context_packages', 'created_at', 'timestamp with time zone'],
             ['decisions', 'id', 'uuid'],
             ['decisions', 'workspace_id', 'uuid'],
             ['decisions', 'outcome', 'character varying'],
             ['decisions', 'rationale', 'text'],
             ['decisions', 'concerns_enterprise_object_id', 'uuid'],
             ['decisions', 'basis_result_id', 'uuid'],
             ['decisions', 'basis_review_id', 'uuid'],
             ['decisions', 'decided_by_actor_id', 'uuid'],
             ['decisions', 'decided_by_membership_id', 'uuid'],
             ['decisions', 'attribution_role', 'character varying'],
             ['decisions', 'approver_is_run_requester', 'boolean'],
             ['decisions', 'request_key', 'character varying'],
             ['decisions', 'request_digest', 'character'],
             ['decisions', 'decided_at', 'timestamp with time zone'],
             ['enterprise_objects', 'id', 'uuid'],
             ['enterprise_objects', 'workspace_id', 'uuid'],
             ['enterprise_objects', 'type', 'character varying'],
             ['enterprise_objects', 'phase', 'character varying'],
             ['enterprise_objects', 'owner_id', 'uuid'],
             ['enterprise_objects', 'created_at', 'timestamp with time zone'],
             ['enterprise_objects', 'updated_at', 'timestamp with time zone'],
             ['enterprise_objects', 'request_problem_statement', 'character varying'],
             ['enterprise_objects', 'request_business_area', 'character varying'],
             ['enterprise_objects', 'request_urgency', 'character varying'],
             ['enterprise_objects', 'request_desired_outcome', 'character varying'],
             ['enterprise_objects', 'request_known_constraints', 'character varying'],
             ['enterprise_objects', 'request_approval_required', 'boolean'],
             ['events', 'id', 'uuid'],
             ['events', 'sequence', 'bigint'],
             ['events', 'workspace_id', 'uuid'],
             ['events', 'event_type', 'character varying'],
             ['events', 'task_id', 'uuid'],
             ['events', 'subject_kind', 'character varying'],
             ['events', 'subject_id', 'uuid'],
             ['events', 'recorded_at', 'timestamp with time zone'],
             ['models', 'id', 'uuid'],
             ['models', 'provider_id', 'uuid'],
             ['models', 'key', 'character varying'],
             ['models', 'release', 'character varying'],
             ['provider_dispatch_fences', 'runtime_session_id', 'uuid'],
             ['provider_dispatch_fences', 'workspace_id', 'uuid'],
             ['provider_dispatch_fences', 'invocation_id', 'uuid'],
             ['provider_dispatch_fences', 'state_version', 'integer'],
             ['provider_dispatch_fences', 'pin_sha256', 'character varying'],
             ['provider_dispatch_fences', 'projection_sha256', 'character varying'],
             ['provider_dispatch_fences', 'request_sha256', 'character varying'],
             ['provider_dispatch_fences', 'request_bytes', 'integer'],
             ['provider_dispatch_fences', 'provider_kind', 'character varying'],
             ['provider_dispatch_fences', 'provider_key', 'character varying'],
             ['provider_dispatch_fences', 'model_key', 'character varying'],
             ['provider_dispatch_fences', 'model_release', 'character varying'],
             ['provider_dispatch_fences', 'phase', 'character varying'],
             ['provider_dispatch_fences', 'version', 'bigint'],
             ['provider_dispatch_fences', 'armed_at', 'timestamp with time zone'],
             ['provider_dispatch_fences', 'outcome_at', 'timestamp with time zone'],
             ['provider_dispatch_fences', 'response_id', 'character varying'],
             ['provider_dispatch_fences', 'observed_model', 'character varying'],
             ['provider_dispatch_fences', 'observed_tier', 'character varying'],
             ['provider_dispatch_fences', 'input_tokens', 'integer'],
             ['provider_dispatch_fences', 'output_tokens', 'integer'],
             ['provider_dispatch_fences', 'http_status', 'integer'],
             ['providers', 'id', 'uuid'],
             ['providers', 'key', 'character varying'],
             ['providers', 'kind', 'character varying'],
             ['result_reviews', 'id', 'uuid'],
             ['result_reviews', 'workspace_id', 'uuid'],
             ['result_reviews', 'result_id', 'uuid'],
             ['result_reviews', 'task_id', 'uuid'],
             ['result_reviews', 'rules_version', 'character varying'],
             ['result_reviews', 'outcome', 'character varying'],
             ['result_reviews', 'reasons', 'jsonb'],
             ['result_reviews', 'result_content_sha256', 'character'],
             ['result_reviews', 'review_invocation_id', 'uuid'],
             ['result_reviews', 'validator_principal', 'character varying'],
             ['result_reviews', 'validator_origin', 'character varying'],
             ['result_reviews', 'authority_basis', 'character varying'],
             ['result_reviews', 'reviewed_at', 'timestamp with time zone'],
             ['results', 'id', 'uuid'],
             ['results', 'workspace_id', 'uuid'],
             ['results', 'task_id', 'uuid'],
             ['results', 'source_session_id', 'uuid'],
             ['results', 'agent_definition_id', 'uuid'],
             ['results', 'format_version', 'character varying'],
             ['results', 'content', 'jsonb'],
             ['results', 'content_sha256', 'character varying'],
             ['results', 'recording_invocation_id', 'uuid'],
             ['results', 'recorder_principal', 'character varying'],
             ['results', 'recorder_origin', 'character varying'],
             ['results', 'authority_basis', 'character varying'],
             ['results', 'recorded_at', 'timestamp with time zone'],
             ['runtime_conclusion_idempotency', 'id', 'uuid'],
             ['runtime_conclusion_idempotency', 'workspace_id', 'uuid'],
             ['runtime_conclusion_idempotency', 'session_id', 'uuid'],
             ['runtime_conclusion_idempotency', 'invocation_id', 'uuid'],
             ['runtime_conclusion_idempotency', 'principal', 'character varying'],
             ['runtime_conclusion_idempotency', 'origin', 'character varying'],
             ['runtime_conclusion_idempotency', 'authority_basis', 'character varying'],
             ['runtime_conclusion_idempotency', 'effect', 'character varying'],
             ['runtime_conclusion_idempotency', 'expected_version', 'integer'],
             ['runtime_conclusion_idempotency', 'created_at', 'timestamp with time zone'],
             ['runtime_conclusion_idempotency', 'expires_at', 'timestamp with time zone'],
             ['runtime_conclusion_idempotency', 'material_evidence', 'jsonb'],
             ['runtime_conclusion_transitions', 'id', 'uuid'],
             ['runtime_conclusion_transitions', 'workspace_id', 'uuid'],
             ['runtime_conclusion_transitions', 'session_id', 'uuid'],
             ['runtime_conclusion_transitions', 'from_phase', 'character varying'],
             ['runtime_conclusion_transitions', 'to_phase', 'character varying'],
             ['runtime_conclusion_transitions', 'disposition', 'character varying'],
             ['runtime_conclusion_transitions', 'reason', 'character varying'],
             ['runtime_conclusion_transitions', 'requester_invocation_id', 'uuid'],
             ['runtime_conclusion_transitions', 'effective_principal', 'character varying'],
             ['runtime_conclusion_transitions', 'authority_basis', 'character varying'],
             ['runtime_conclusion_transitions', 'state_version', 'integer'],
             ['runtime_conclusion_transitions', 'observations', 'jsonb'],
             ['runtime_output_handoffs', 'id', 'uuid'],
             ['runtime_output_handoffs', 'workspace_id', 'uuid'],
             ['runtime_output_handoffs', 'session_id', 'uuid'],
             ['runtime_output_handoffs', 'format_version', 'character varying'],
             ['runtime_output_handoffs', 'content', 'jsonb'],
             ['runtime_sessions', 'id', 'uuid'],
             ['runtime_sessions', 'workspace_id', 'uuid'],
             ['runtime_sessions', 'task_id', 'uuid'],
             ['runtime_sessions', 'agent_definition_id', 'uuid'],
             ['runtime_sessions', 'created_at', 'timestamp with time zone'],
             ['runtime_sessions', 'phase', 'character varying'],
             ['runtime_sessions', 'state_version', 'integer'],
             ['runtime_sessions', 'disposition', 'character varying'],
             ['runtime_start_idempotency', 'id', 'uuid'],
             ['runtime_start_idempotency', 'workspace_id', 'uuid'],
             ['runtime_start_idempotency', 'requester_id', 'uuid'],
             ['runtime_start_idempotency', 'membership_id', 'uuid'],
             ['runtime_start_idempotency', 'authority_basis', 'character varying'],
             ['runtime_start_idempotency', 'request_key', 'character varying'],
             ['runtime_start_idempotency', 'task_id', 'uuid'],
             ['runtime_start_idempotency', 'operation', 'character varying'],
             ['runtime_start_idempotency', 'effect_version', 'character varying'],
             ['runtime_start_idempotency', 'created_at', 'timestamp with time zone'],
             ['runtime_start_idempotency', 'expires_at', 'timestamp with time zone'],
             ['runtime_start_idempotency', 'material_evidence', 'jsonb'],
             ['runtime_start_idempotency', 'session_id', 'uuid'],
             ['runtime_start_transitions', 'id', 'uuid'],
             ['runtime_start_transitions', 'workspace_id', 'uuid'],
             ['runtime_start_transitions', 'session_id', 'uuid'],
             ['runtime_start_transitions', 'package_id', 'uuid'],
             ['runtime_start_transitions', 'from_phase', 'character varying'],
             ['runtime_start_transitions', 'to_phase', 'character varying'],
             ['runtime_start_transitions', 'disposition', 'character varying'],
             ['runtime_start_transitions', 'reason', 'character varying'],
             ['runtime_start_transitions', 'request_id', 'character varying'],
             ['runtime_start_transitions', 'authority_basis', 'character varying'],
             ['runtime_start_transitions', 'requester_id', 'uuid'],
             ['runtime_start_transitions', 'effective_actor_id', 'uuid'],
             ['runtime_start_transitions', 'state_version', 'integer'],
             ['runtime_start_transitions', 'e1_pin', 'jsonb'],
             ['runtime_start_transitions', 'projection_definition', 'jsonb'],
             ['runtime_start_transitions', 'projection_sha256', 'character varying'],
             ['runtime_start_transitions', 'dispatch_invocation_id', 'uuid'],
             ['runtime_start_transitions', 'task_id', 'uuid'],
             ['runtime_start_transitions', 'task_attempt_seq', 'bigint'],
             ['spend_months', 'scope_key', 'text'],
             ['spend_months', 'month_utc', 'date'],
             ['spend_months', 'cap_micro_usd', 'bigint'],
             ['spend_months', 'reserved_micro_usd', 'bigint'],
             ['spend_months', 'settled_micro_usd', 'bigint'],
             ['spend_months', 'overrun_micro_usd', 'numeric'],
             ['spend_months', 'frozen_at', 'timestamp with time zone'],
             ['spend_months', 'frozen_reason', 'text'],
             ['spend_months', 'version', 'bigint'],
             ['spend_reservations', 'runtime_session_id', 'uuid'],
             ['spend_reservations', 'scope_key', 'text'],
             ['spend_reservations', 'month_utc', 'date'],
             ['spend_reservations', 'amount_micro_usd', 'bigint'],
             ['spend_reservations', 'admission_bound_micro_usd', 'bigint'],
             ['spend_reservations', 'state', 'text'],
             ['spend_reservations', 'evidence_kind', 'text'],
             ['spend_reservations', 'evidence_ref', 'text'],
             ['spend_reservations', 'charged_micro_usd', 'bigint'],
             ['spend_reservations', 'overrun_micro_usd', 'bigint'],
             ['spend_reservations', 'created_at', 'timestamp with time zone'],
             ['spend_reservations', 'evidence_recorded_at', 'timestamp with time zone'],
             ['spend_reservations', 'version', 'bigint'],
             ['spend_reservations', 'adverse_pending_at', 'timestamp with time zone'],
             ['task_outcome_records', 'id', 'uuid'],
             ['task_outcome_records', 'workspace_id', 'uuid'],
             ['task_outcome_records', 'task_id', 'uuid'],
             ['task_outcome_records', 'previous_record_id', 'uuid'],
             ['task_outcome_records', 'kind', 'character varying'],
             ['task_outcome_records', 'phase_before', 'character varying'],
             ['task_outcome_records', 'phase_after', 'character varying'],
             ['task_outcome_records', 'basis_decision_id', 'uuid'],
             ['task_outcome_records', 'basis_attempt_seq', 'bigint'],
             ['task_outcome_records', 'actor_id', 'uuid'],
             ['task_outcome_records', 'membership_id', 'uuid'],
             ['task_outcome_records', 'recorded_at', 'timestamp with time zone'],
             ['tasks', 'id', 'uuid'],
             ['tasks', 'workspace_id', 'uuid'],
             ['tasks', 'phase', 'character varying'],
             ['tasks', 'source_object_id', 'uuid'],
             ['tasks', 'created_at', 'timestamp with time zone'],
             ['tasks', 'updated_at', 'timestamp with time zone'],
             ['users', 'id', 'uuid'],
             ['users', 'created_at', 'timestamp with time zone'],
             ['users', 'updated_at', 'timestamp with time zone'],
             ['users', 'auth_issuer', 'character varying'],
             ['users', 'auth_subject', 'character varying'],
             ['users', 'deactivated_at', 'timestamp with time zone'],
             ['workspace_memberships', 'id', 'uuid'],
             ['workspace_memberships', 'workspace_id', 'uuid'],
             ['workspace_memberships', 'user_id', 'uuid'],
             ['workspace_memberships', 'role', 'character varying'],
             ['workspace_memberships', 'created_at', 'timestamp with time zone'],
             ['workspace_provider_configurations', 'id', 'uuid'],
             ['workspace_provider_configurations', 'workspace_id', 'uuid'],
             ['workspace_provider_configurations', 'provider_id', 'uuid'],
             ['workspace_provider_configurations', 'enabled', 'boolean'],
             ['workspace_provider_configurations', 'credentials_reference', 'character varying'],
             ['workspace_provider_configurations', 'provider_kind', 'character varying'],
             ['workspaces', 'id', 'uuid'],
             ['workspaces', 'name', 'character varying'],
             ['workspaces', 'owner_id', 'uuid'],
             ['workspaces', 'created_at', 'timestamp with time zone'],
             ['workspaces', 'updated_at', 'timestamp with time zone']],
 'foreign_keys': [['fk_agent_configurations_agent_definition_id_agent_definitions',
                   'agent_configurations',
                   'agent_definitions'],
                  ['fk_agent_configurations_model_id_models', 'agent_configurations', 'models'],
                  ['fk_agent_configurations_workspace_id_workspaces',
                   'agent_configurations',
                   'workspaces'],
                  ['fk_agent_definitions_owner_id_users', 'agent_definitions', 'users'],
                  ['fk_agent_definitions_workspace_id_workspaces',
                   'agent_definitions',
                   'workspaces'],
                  ['fk_audit_records_workspace_id_workspaces', 'audit_records', 'workspaces'],
                  ['fk_business_request_idempotency_eo_id_enterprise_objects',
                   'business_request_idempotency',
                   'enterprise_objects'],
                  ['fk_business_request_idempotency_task_id_tasks',
                   'business_request_idempotency',
                   'tasks'],
                  ['fk_business_request_idempotency_workspace_id_workspaces',
                   'business_request_idempotency',
                   'workspaces'],
                  ['fk_context_packages_workspace_id_workspaces', 'context_packages', 'workspaces'],
                  ['fk_decisions_workspace_id_workspaces', 'decisions', 'workspaces'],
                  ['fk_enterprise_objects_owner_id_users', 'enterprise_objects', 'users'],
                  ['fk_enterprise_objects_workspace_id_workspaces',
                   'enterprise_objects',
                   'workspaces'],
                  ['fk_events_task_id_tasks', 'events', 'tasks'],
                  ['fk_events_workspace_id_workspaces', 'events', 'workspaces'],
                  ['fk_models_provider_id_providers', 'models', 'providers'],
                  ['fk_provider_dispatch_fences_session_workspace',
                   'provider_dispatch_fences',
                   'runtime_sessions'],
                  ['fk_result_reviews_result_id_results', 'result_reviews', 'results'],
                  ['fk_result_reviews_task_id_tasks', 'result_reviews', 'tasks'],
                  ['fk_result_reviews_workspace_id_workspaces', 'result_reviews', 'workspaces'],
                  ['fk_results_task_id_tasks', 'results', 'tasks'],
                  ['fk_results_workspace_id_workspaces', 'results', 'workspaces'],
                  ['fk_runtime_conclusion_idempotency_session_id_runtime_sessions',
                   'runtime_conclusion_idempotency',
                   'runtime_sessions'],
                  ['fk_runtime_conclusion_idempotency_workspace_id_workspaces',
                   'runtime_conclusion_idempotency',
                   'workspaces'],
                  ['fk_runtime_conclusion_transitions_session_id_runtime_sessions',
                   'runtime_conclusion_transitions',
                   'runtime_sessions'],
                  ['fk_runtime_conclusion_transitions_workspace_id_workspaces',
                   'runtime_conclusion_transitions',
                   'workspaces'],
                  ['fk_runtime_output_handoffs_session_id_runtime_sessions',
                   'runtime_output_handoffs',
                   'runtime_sessions'],
                  ['fk_runtime_output_handoffs_workspace_id_workspaces',
                   'runtime_output_handoffs',
                   'workspaces'],
                  ['fk_runtime_sessions_agent_definition_id_agent_definitions',
                   'runtime_sessions',
                   'agent_definitions'],
                  ['fk_runtime_sessions_task_id_tasks', 'runtime_sessions', 'tasks'],
                  ['fk_runtime_sessions_workspace_id_workspaces', 'runtime_sessions', 'workspaces'],
                  ['fk_runtime_start_idempotency_session_id_runtime_sessions',
                   'runtime_start_idempotency',
                   'runtime_sessions'],
                  ['fk_runtime_start_idempotency_workspace_id_workspaces',
                   'runtime_start_idempotency',
                   'workspaces'],
                  ['fk_runtime_start_transitions_package_id_context_packages',
                   'runtime_start_transitions',
                   'context_packages'],
                  ['fk_runtime_start_transitions_session_id_runtime_sessions',
                   'runtime_start_transitions',
                   'runtime_sessions'],
                  ['fk_runtime_start_transitions_workspace_id_workspaces',
                   'runtime_start_transitions',
                   'workspaces'],
                  ['fk_spend_reservations_runtime_session_id_runtime_sessions',
                   'spend_reservations',
                   'runtime_sessions'],
                  ['fk_spend_reservations_scope_key_spend_months',
                   'spend_reservations',
                   'spend_months'],
                  ['fk_task_outcome_records_task_id_tasks', 'task_outcome_records', 'tasks'],
                  ['fk_task_outcome_records_workspace_id_workspaces',
                   'task_outcome_records',
                   'workspaces'],
                  ['fk_tasks_source_object_id_enterprise_objects', 'tasks', 'enterprise_objects'],
                  ['fk_tasks_workspace_id_workspaces', 'tasks', 'workspaces'],
                  ['fk_workspace_memberships_user_id_users', 'workspace_memberships', 'users'],
                  ['fk_workspace_memberships_workspace_id_workspaces',
                   'workspace_memberships',
                   'workspaces'],
                  ['fk_workspace_provider_configurations_provider_id_providers',
                   'workspace_provider_configurations',
                   'providers'],
                  ['fk_workspace_provider_configurations_provider_kind',
                   'workspace_provider_configurations',
                   'providers'],
                  ['fk_workspace_provider_configurations_workspace_id_workspaces',
                   'workspace_provider_configurations',
                   'workspaces'],
                  ['fk_workspaces_owner_id_users', 'workspaces', 'users']],
 'indexes': [['agent_configurations',
              'ix_agent_configurations_workspace_id',
              'CREATE INDEX ix_agent_configurations_workspace_id ON public.agent_configurations '
              'USING btree (workspace_id)'],
             ['agent_configurations',
              'pk_agent_configurations',
              'CREATE UNIQUE INDEX pk_agent_configurations ON public.agent_configurations USING '
              'btree (id)'],
             ['agent_configurations',
              'uq_agent_configurations_workspace_agent_definition',
              'CREATE UNIQUE INDEX uq_agent_configurations_workspace_agent_definition ON '
              'public.agent_configurations USING btree (workspace_id, agent_definition_id)'],
             ['agent_definitions',
              'ix_agent_definitions_owner_id',
              'CREATE INDEX ix_agent_definitions_owner_id ON public.agent_definitions USING btree '
              '(owner_id)'],
             ['agent_definitions',
              'ix_agent_definitions_workspace_id',
              'CREATE INDEX ix_agent_definitions_workspace_id ON public.agent_definitions USING '
              'btree (workspace_id)'],
             ['agent_definitions',
              'pk_agent_definitions',
              'CREATE UNIQUE INDEX pk_agent_definitions ON public.agent_definitions USING btree '
              '(id)'],
             ['alembic_version',
              'alembic_version_pkc',
              'CREATE UNIQUE INDEX alembic_version_pkc ON public.alembic_version USING btree '
              '(version_num)'],
             ['audit_records',
              'ix_audit_records_workspace_id',
              'CREATE INDEX ix_audit_records_workspace_id ON public.audit_records USING btree '
              '(workspace_id)'],
             ['audit_records',
              'pk_audit_records',
              'CREATE UNIQUE INDEX pk_audit_records ON public.audit_records USING btree (id)'],
             ['audit_records',
              'uq_audit_bootstrap_action',
              'CREATE UNIQUE INDEX uq_audit_bootstrap_action ON public.audit_records USING btree '
              "(action) WHERE ((action)::text = ANY ((ARRAY['user.bootstrap_created'::character "
              "varying, 'workspace.bootstrap_created'::character varying, "
              "'workspace_membership.bootstrap_created'::character varying])::text[]))"],
             ['audit_records',
              'uq_audit_bootstrap_workspace_action',
              'CREATE UNIQUE INDEX uq_audit_bootstrap_workspace_action ON public.audit_records '
              'USING btree (workspace_id, action) WHERE ((action)::text = ANY '
              "((ARRAY['user.bootstrap_created'::character varying, "
              "'workspace.bootstrap_created'::character varying, "
              "'workspace_membership.bootstrap_created'::character varying])::text[]))"],
             ['business_request_idempotency',
              'pk_business_request_idempotency',
              'CREATE UNIQUE INDEX pk_business_request_idempotency ON '
              'public.business_request_idempotency USING btree (id)'],
             ['business_request_idempotency',
              'uq_business_request_idempotency_enterprise_object_id',
              'CREATE UNIQUE INDEX uq_business_request_idempotency_enterprise_object_id ON '
              'public.business_request_idempotency USING btree (enterprise_object_id)'],
             ['business_request_idempotency',
              'uq_business_request_idempotency_scope_key',
              'CREATE UNIQUE INDEX uq_business_request_idempotency_scope_key ON '
              'public.business_request_idempotency USING btree (workspace_id, requester_id, '
              'request_key)'],
             ['business_request_idempotency',
              'uq_business_request_idempotency_task_id',
              'CREATE UNIQUE INDEX uq_business_request_idempotency_task_id ON '
              'public.business_request_idempotency USING btree (task_id)'],
             ['context_packages',
              'ix_context_packages_workspace_id',
              'CREATE INDEX ix_context_packages_workspace_id ON public.context_packages USING '
              'btree (workspace_id)'],
             ['context_packages',
              'pk_context_packages',
              'CREATE UNIQUE INDEX pk_context_packages ON public.context_packages USING btree '
              '(id)'],
             ['decisions',
              'pk_decisions',
              'CREATE UNIQUE INDEX pk_decisions ON public.decisions USING btree (id)'],
             ['decisions',
              'uq_decisions_basis_result_id',
              'CREATE UNIQUE INDEX uq_decisions_basis_result_id ON public.decisions USING btree '
              '(basis_result_id)'],
             ['decisions',
              'uq_decisions_basis_review_id',
              'CREATE UNIQUE INDEX uq_decisions_basis_review_id ON public.decisions USING btree '
              '(basis_review_id)'],
             ['decisions',
              'uq_decisions_workspace_actor_request_key',
              'CREATE UNIQUE INDEX uq_decisions_workspace_actor_request_key ON public.decisions '
              'USING btree (workspace_id, decided_by_actor_id, request_key)'],
             ['enterprise_objects',
              'ix_enterprise_objects_owner_id',
              'CREATE INDEX ix_enterprise_objects_owner_id ON public.enterprise_objects USING '
              'btree (owner_id)'],
             ['enterprise_objects',
              'ix_enterprise_objects_workspace_id',
              'CREATE INDEX ix_enterprise_objects_workspace_id ON public.enterprise_objects USING '
              'btree (workspace_id)'],
             ['enterprise_objects',
              'pk_enterprise_objects',
              'CREATE UNIQUE INDEX pk_enterprise_objects ON public.enterprise_objects USING btree '
              '(id)'],
             ['events',
              'ix_events_workspace_id',
              'CREATE INDEX ix_events_workspace_id ON public.events USING btree (workspace_id)'],
             ['events',
              'ix_events_workspace_task_time_sequence',
              'CREATE INDEX ix_events_workspace_task_time_sequence ON public.events USING btree '
              '(workspace_id, task_id, recorded_at, sequence)'],
             ['events',
              'pk_events',
              'CREATE UNIQUE INDEX pk_events ON public.events USING btree (id)'],
             ['events',
              'uq_events_sequence',
              'CREATE UNIQUE INDEX uq_events_sequence ON public.events USING btree (sequence)'],
             ['models',
              'pk_models',
              'CREATE UNIQUE INDEX pk_models ON public.models USING btree (id)'],
             ['models',
              'uq_models_provider_key_release',
              'CREATE UNIQUE INDEX uq_models_provider_key_release ON public.models USING btree '
              '(provider_id, key, release)'],
             ['provider_dispatch_fences',
              'pk_provider_dispatch_fences',
              'CREATE UNIQUE INDEX pk_provider_dispatch_fences ON public.provider_dispatch_fences '
              'USING btree (runtime_session_id)'],
             ['providers',
              'pk_providers',
              'CREATE UNIQUE INDEX pk_providers ON public.providers USING btree (id)'],
             ['providers',
              'uq_providers_id_kind',
              'CREATE UNIQUE INDEX uq_providers_id_kind ON public.providers USING btree (id, '
              'kind)'],
             ['providers',
              'uq_providers_key',
              'CREATE UNIQUE INDEX uq_providers_key ON public.providers USING btree (key)'],
             ['result_reviews',
              'pk_result_reviews',
              'CREATE UNIQUE INDEX pk_result_reviews ON public.result_reviews USING btree (id)'],
             ['result_reviews',
              'uq_result_reviews_result_id',
              'CREATE UNIQUE INDEX uq_result_reviews_result_id ON public.result_reviews USING '
              'btree (result_id)'],
             ['results',
              'ix_results_task_id',
              'CREATE INDEX ix_results_task_id ON public.results USING btree (task_id)'],
             ['results',
              'ix_results_workspace_id',
              'CREATE INDEX ix_results_workspace_id ON public.results USING btree (workspace_id)'],
             ['results',
              'pk_results',
              'CREATE UNIQUE INDEX pk_results ON public.results USING btree (id)'],
             ['results',
              'uq_results_source_session_id',
              'CREATE UNIQUE INDEX uq_results_source_session_id ON public.results USING btree '
              '(source_session_id)'],
             ['runtime_conclusion_idempotency',
              'ix_runtime_conclusion_idempotency_workspace_id',
              'CREATE INDEX ix_runtime_conclusion_idempotency_workspace_id ON '
              'public.runtime_conclusion_idempotency USING btree (workspace_id)'],
             ['runtime_conclusion_idempotency',
              'pk_runtime_conclusion_idempotency',
              'CREATE UNIQUE INDEX pk_runtime_conclusion_idempotency ON '
              'public.runtime_conclusion_idempotency USING btree (id)'],
             ['runtime_conclusion_idempotency',
              'uq_runtime_conclusion_idempotency_session_id',
              'CREATE UNIQUE INDEX uq_runtime_conclusion_idempotency_session_id ON '
              'public.runtime_conclusion_idempotency USING btree (session_id)'],
             ['runtime_conclusion_transitions',
              'ix_runtime_conclusion_transitions_workspace_id',
              'CREATE INDEX ix_runtime_conclusion_transitions_workspace_id ON '
              'public.runtime_conclusion_transitions USING btree (workspace_id)'],
             ['runtime_conclusion_transitions',
              'pk_runtime_conclusion_transitions',
              'CREATE UNIQUE INDEX pk_runtime_conclusion_transitions ON '
              'public.runtime_conclusion_transitions USING btree (id)'],
             ['runtime_conclusion_transitions',
              'uq_runtime_conclusion_transitions_session_id',
              'CREATE UNIQUE INDEX uq_runtime_conclusion_transitions_session_id ON '
              'public.runtime_conclusion_transitions USING btree (session_id)'],
             ['runtime_output_handoffs',
              'ix_runtime_output_handoffs_workspace_id',
              'CREATE INDEX ix_runtime_output_handoffs_workspace_id ON '
              'public.runtime_output_handoffs USING btree (workspace_id)'],
             ['runtime_output_handoffs',
              'pk_runtime_output_handoffs',
              'CREATE UNIQUE INDEX pk_runtime_output_handoffs ON public.runtime_output_handoffs '
              'USING btree (id)'],
             ['runtime_output_handoffs',
              'uq_runtime_output_handoffs_session_id',
              'CREATE UNIQUE INDEX uq_runtime_output_handoffs_session_id ON '
              'public.runtime_output_handoffs USING btree (session_id)'],
             ['runtime_sessions',
              'ix_runtime_sessions_workspace_id',
              'CREATE INDEX ix_runtime_sessions_workspace_id ON public.runtime_sessions USING '
              'btree (workspace_id)'],
             ['runtime_sessions',
              'pk_runtime_sessions',
              'CREATE UNIQUE INDEX pk_runtime_sessions ON public.runtime_sessions USING btree '
              '(id)'],
             ['runtime_sessions',
              'uq_runtime_sessions_id_workspace_id',
              'CREATE UNIQUE INDEX uq_runtime_sessions_id_workspace_id ON public.runtime_sessions '
              'USING btree (id, workspace_id)'],
             ['runtime_sessions',
              'uq_runtime_sessions_running_task',
              'CREATE UNIQUE INDEX uq_runtime_sessions_running_task ON public.runtime_sessions '
              "USING btree (task_id) WHERE ((phase)::text = 'running'::text)"],
             ['runtime_start_idempotency',
              'ix_runtime_start_idempotency_workspace_id',
              'CREATE INDEX ix_runtime_start_idempotency_workspace_id ON '
              'public.runtime_start_idempotency USING btree (workspace_id)'],
             ['runtime_start_idempotency',
              'pk_runtime_start_idempotency',
              'CREATE UNIQUE INDEX pk_runtime_start_idempotency ON '
              'public.runtime_start_idempotency USING btree (id)'],
             ['runtime_start_idempotency',
              'uq_runtime_start_idempotency_scope_key',
              'CREATE UNIQUE INDEX uq_runtime_start_idempotency_scope_key ON '
              'public.runtime_start_idempotency USING btree (workspace_id, requester_id, '
              'request_key)'],
             ['runtime_start_idempotency',
              'uq_runtime_start_idempotency_session_id',
              'CREATE UNIQUE INDEX uq_runtime_start_idempotency_session_id ON '
              'public.runtime_start_idempotency USING btree (session_id)'],
             ['runtime_start_transitions',
              'ix_runtime_start_transitions_workspace_id',
              'CREATE INDEX ix_runtime_start_transitions_workspace_id ON '
              'public.runtime_start_transitions USING btree (workspace_id)'],
             ['runtime_start_transitions',
              'pk_runtime_start_transitions',
              'CREATE UNIQUE INDEX pk_runtime_start_transitions ON '
              'public.runtime_start_transitions USING btree (id)'],
             ['runtime_start_transitions',
              'uq_runtime_start_transitions_package_id',
              'CREATE UNIQUE INDEX uq_runtime_start_transitions_package_id ON '
              'public.runtime_start_transitions USING btree (package_id)'],
             ['runtime_start_transitions',
              'uq_runtime_start_transitions_session_id',
              'CREATE UNIQUE INDEX uq_runtime_start_transitions_session_id ON '
              'public.runtime_start_transitions USING btree (session_id)'],
             ['runtime_start_transitions',
              'uq_start_task_attempt_seq',
              'CREATE UNIQUE INDEX uq_start_task_attempt_seq ON public.runtime_start_transitions '
              'USING btree (task_id, task_attempt_seq)'],
             ['spend_months',
              'pk_spend_months',
              'CREATE UNIQUE INDEX pk_spend_months ON public.spend_months USING btree (scope_key, '
              'month_utc)'],
             ['spend_reservations',
              'pk_spend_reservations',
              'CREATE UNIQUE INDEX pk_spend_reservations ON public.spend_reservations USING btree '
              '(runtime_session_id)'],
             ['task_outcome_records',
              'pk_task_outcome_records',
              'CREATE UNIQUE INDEX pk_task_outcome_records ON public.task_outcome_records USING '
              'btree (id)'],
             ['task_outcome_records',
              'uq_task_outcome_records_basis_decision_id',
              'CREATE UNIQUE INDEX uq_task_outcome_records_basis_decision_id ON '
              'public.task_outcome_records USING btree (basis_decision_id)'],
             ['task_outcome_records',
              'uq_task_outcome_records_task_predecessor',
              'CREATE UNIQUE INDEX uq_task_outcome_records_task_predecessor ON '
              'public.task_outcome_records USING btree (task_id, previous_record_id) NULLS NOT '
              'DISTINCT'],
             ['tasks',
              'ix_tasks_source_object_id',
              'CREATE INDEX ix_tasks_source_object_id ON public.tasks USING btree '
              '(source_object_id)'],
             ['tasks',
              'ix_tasks_workspace_id',
              'CREATE INDEX ix_tasks_workspace_id ON public.tasks USING btree (workspace_id)'],
             ['tasks', 'pk_tasks', 'CREATE UNIQUE INDEX pk_tasks ON public.tasks USING btree (id)'],
             ['users', 'pk_users', 'CREATE UNIQUE INDEX pk_users ON public.users USING btree (id)'],
             ['users',
              'uq_users_auth_issuer_auth_subject',
              'CREATE UNIQUE INDEX uq_users_auth_issuer_auth_subject ON public.users USING btree '
              '(auth_issuer, auth_subject)'],
             ['workspace_memberships',
              'ix_workspace_memberships_user_id',
              'CREATE INDEX ix_workspace_memberships_user_id ON public.workspace_memberships USING '
              'btree (user_id)'],
             ['workspace_memberships',
              'ix_workspace_memberships_workspace_id',
              'CREATE INDEX ix_workspace_memberships_workspace_id ON public.workspace_memberships '
              'USING btree (workspace_id)'],
             ['workspace_memberships',
              'pk_workspace_memberships',
              'CREATE UNIQUE INDEX pk_workspace_memberships ON public.workspace_memberships USING '
              'btree (id)'],
             ['workspace_memberships',
              'uq_workspace_memberships_workspace_id',
              'CREATE UNIQUE INDEX uq_workspace_memberships_workspace_id ON '
              'public.workspace_memberships USING btree (workspace_id, user_id)'],
             ['workspace_provider_configurations',
              'ix_workspace_provider_configurations_workspace_id',
              'CREATE INDEX ix_workspace_provider_configurations_workspace_id ON '
              'public.workspace_provider_configurations USING btree (workspace_id)'],
             ['workspace_provider_configurations',
              'pk_workspace_provider_configurations',
              'CREATE UNIQUE INDEX pk_workspace_provider_configurations ON '
              'public.workspace_provider_configurations USING btree (id)'],
             ['workspace_provider_configurations',
              'uq_workspace_provider_configurations_workspace_provider',
              'CREATE UNIQUE INDEX uq_workspace_provider_configurations_workspace_provider ON '
              'public.workspace_provider_configurations USING btree (workspace_id, provider_id)'],
             ['workspaces',
              'ix_workspaces_owner_id',
              'CREATE INDEX ix_workspaces_owner_id ON public.workspaces USING btree (owner_id)'],
             ['workspaces',
              'pk_workspaces',
              'CREATE UNIQUE INDEX pk_workspaces ON public.workspaces USING btree (id)']],
 'revisions': ['wp23_02'],
 'tables': ['agent_configurations',
            'agent_definitions',
            'alembic_version',
            'audit_records',
            'business_request_idempotency',
            'context_packages',
            'decisions',
            'enterprise_objects',
            'events',
            'models',
            'provider_dispatch_fences',
            'providers',
            'result_reviews',
            'results',
            'runtime_conclusion_idempotency',
            'runtime_conclusion_transitions',
            'runtime_output_handoffs',
            'runtime_sessions',
            'runtime_start_idempotency',
            'runtime_start_transitions',
            'spend_months',
            'spend_reservations',
            'task_outcome_records',
            'tasks',
            'users',
            'workspace_memberships',
            'workspace_provider_configurations',
            'workspaces']}
CONTEXT_NAMES = (
    "GITHUB_REPOSITORY", "GITHUB_REPOSITORY_OWNER", "GITHUB_WORKFLOW_REF",
    "GITHUB_JOB", "GITHUB_EVENT_NAME", "GITHUB_REF", "GITHUB_BASE_REF",
    "GITHUB_HEAD_REF", "BIZZI_EVENT_HEAD_REPOSITORY", "BIZZI_EVENT_HEAD_SHA",
    "BIZZI_CHECKOUT_SHA", "GITHUB_ACTIONS", "RUNNER_ENVIRONMENT",
    "GITHUB_SHA", "BIZZI_PUSH_BEFORE", "BIZZI_PUSH_AFTER",
    "BIZZI_PUSH_FORCED", "BIZZI_PUSH_DELETED",
)
QUERIES = {
    "identity": "SELECT current_database(), current_user",
    "system_identifier": "SELECT system_identifier::text FROM pg_control_system()",
    "psql_address": "SELECT host(inet_server_addr()), inet_server_port()",
    "tables": "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename",
    "revisions": "SELECT version_num FROM alembic_version ORDER BY version_num",
    "columns": ("SELECT table_name,column_name,data_type FROM information_schema.columns "
                "WHERE table_schema='public' ORDER BY table_name,ordinal_position"),
    "indexes": ("SELECT tablename,indexname,indexdef FROM pg_indexes "
                "WHERE schemaname='public' ORDER BY tablename,indexname"),
    "foreign_keys": ("SELECT conname,conrelid::regclass::text,confrelid::regclass::text "
                     "FROM pg_constraint WHERE contype='f' "
                     "AND connamespace='public'::regnamespace ORDER BY conname"),
}
FIELDS = {"status", "reason", "repository", "event", "pr", "head_sha", "checkout_sha",
          "checkout_tree", "run_id", "attempt", "job", "runner_environment", "image",
          "container_id", "project", "network", "storage_kind", "system_identifier",
          "host", "port", "database", "role", "migration_revision", "schema_sha256",
          "schema_match", "table_counts", "health_status", "intake_unavailable",
          "observed_utc", "disposal_basis", "push_before", "push_after",
          "push_forced", "push_deleted"}


# Public error vocabulary is closed; arbitrary exception text never becomes a reason.
FAILURE_REASONS = frozenset({
    "context", "checkout", "summary-fields", "summary-value", "rows",
    "fresh-evidence", "command", "metadata", "container", "storage", "destination",
    "fresh-project", "fresh-schema", "schema", "health", "intake",
})


class EvidenceRefused(ValueError):
    """Only a fixed safe reason code is public."""


def need(value: object, reason: str) -> None:
    if not value:
        raise EvidenceRefused(reason)


def canonical_schema(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def validate_context(env: dict[str, str]) -> dict[str, str]:
    need(not any(k in env for k in ("BIZZI_PR_HEAD_SHA", "BIZZI_PR_HEAD_REPOSITORY")), "context")
    ref = env.get("GITHUB_REF", "")
    sha = env.get("BIZZI_EVENT_HEAD_SHA", "")
    fixed = {"GITHUB_REPOSITORY": REPOSITORY, "GITHUB_REPOSITORY_OWNER": "ArtheosClub",
             "GITHUB_JOB": "compose-e2e", "GITHUB_ACTIONS": "true",
             "RUNNER_ENVIRONMENT": "github-hosted"}
    need(all(env.get(k) == v for k, v in fixed.items()), "context")
    event = env.get("GITHUB_EVENT_NAME")
    if event == "pull_request":
        need(env.get("GITHUB_BASE_REF") == "main" and
             re.fullmatch(r"feat/wp[0-9]{2}[a-z]?-[a-z0-9-]+", env.get("GITHUB_HEAD_REF", ""))
             is not None and
             env.get("BIZZI_EVENT_HEAD_REPOSITORY") == REPOSITORY and
             re.fullmatch(r"refs/pull/[1-9][0-9]*/merge", ref), "context")
        need(not any(env.get(k) for k in
             ("BIZZI_PUSH_BEFORE", "BIZZI_PUSH_AFTER", "BIZZI_PUSH_FORCED", "BIZZI_PUSH_DELETED")),
             "context")
    elif event == "push":
        need(ref == "refs/heads/main" and not any(env.get(k) for k in
             ("GITHUB_BASE_REF", "GITHUB_HEAD_REF", "BIZZI_EVENT_HEAD_REPOSITORY")), "context")
        need(env.get("GITHUB_SHA") == env.get("BIZZI_PUSH_AFTER") == sha and
             re.fullmatch(r"[0-9a-f]{40}", env.get("BIZZI_PUSH_BEFORE", "")) and
             env.get("BIZZI_PUSH_FORCED") in {"true", "false"} and
             env.get("BIZZI_PUSH_DELETED") == "false", "context")
    else:
        raise EvidenceRefused("context")
    need(env.get("GITHUB_WORKFLOW_REF") ==
         f"{REPOSITORY}/.github/workflows/backend-ci.yml@{ref}", "context")
    need(re.fullmatch(r"[0-9a-f]{40}", sha) and env.get("BIZZI_CHECKOUT_SHA") == sha, "checkout")
    for name in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"):
        need(re.fullmatch(r"[1-9][0-9]*", env.get(name, "")), "context")
    return {k: env.get(k, "") for k in CONTEXT_NAMES}


def validate_summary(value: dict[str, Any]) -> None:
    need(set(value) == FIELDS, "summary-fields")
    fixed = {"status": "PASS", "reason": "verified", "repository": REPOSITORY,
             "job": "compose-e2e", "runner_environment": "github-hosted",
             "image": "postgres:18.4-alpine", "storage_kind": "tmpfs",
             "host": "postgres-test", "port": 5432, "database": "bizzi_test", "role": "bizzi",
             "migration_revision": MIGRATION_REVISION, "schema_sha256": SCHEMA_SHA256,
             "schema_match": True, "health_status": 200, "intake_unavailable": True,
             "disposal_basis": "github-hosted-vm-platform-disposal"}
    need(
        all(type(value[k]) is type(v) and value[k] == v for k, v in fixed.items()),
        "summary-value",
    )
    for name, pattern in {
        "head_sha": r"[0-9a-f]{40}", "checkout_sha": r"[0-9a-f]{40}",
        "checkout_tree": r"[0-9a-f]{40}", "container_id": r"[0-9a-f]{64}",
        "system_identifier": r"[0-9]{1,20}", "project": r"bizzi-ci-[1-9][0-9]*-[1-9][0-9]*",
        "network": r"bizzi-ci-[1-9][0-9]*-[1-9][0-9]*_default",
    }.items():
        need(
            isinstance(value[name], str) and re.fullmatch(pattern, str(value[name])),
            "summary-value",
        )
    need(value["checkout_sha"] == value["head_sha"], "checkout")
    if value["event"] == "pull_request":
        need(type(value["pr"]) is int and value["pr"] > 0 and
             all(value[k] is None for k in
                 ("push_before", "push_after", "push_forced", "push_deleted")), "summary-value")
    elif value["event"] == "push":
        need(value["pr"] is None and
             isinstance(value["push_before"], str) and
             re.fullmatch(r"[0-9a-f]{40}", value["push_before"]) and
             value["push_after"] == value["head_sha"] and
             type(value["push_forced"]) is bool and value["push_deleted"] is False, "summary-value")
    else:
        raise EvidenceRefused("summary-value")
    for name in ("run_id", "attempt"):
        need(type(value[name]) is int and int(str(value[name])) > 0, "summary-value")
    counts = value["table_counts"]
    need(type(counts) is dict and set(counts) == set(TABLES), "rows")
    need(all(type(v) is int and v == 0 for v in counts.values()), "rows")
    need(isinstance(value["observed_utc"], str), "summary-value")
    stamp = datetime.fromisoformat(str(value["observed_utc"]))
    need(stamp.utcoffset() == UTC.utcoffset(stamp), "summary-value")
    need(value["project"] == f"bizzi-ci-{value['run_id']}-{value['attempt']}" and
         value["network"] == f"{value['project']}_default", "summary-value")


class Collector:
    def __init__(self, root: Path, env: dict[str, str]) -> None:
        self.context = validate_context(env)
        need(root.is_absolute() and not root.exists(), "fresh-evidence")
        root.mkdir()
        self.root = root
        self.env = env
        self.project = f"bizzi-ci-{env['GITHUB_RUN_ID']}-{env['GITHUB_RUN_ATTEMPT']}"
        self.prefix = ["docker", "compose", "-f", "docker-compose.ci.yml", "-p", self.project]
        self.sequence = 0

    def command(self, argv: list[str], *, input_text: str | None = None) -> str:
        self.sequence += 1
        try:
            result = subprocess.run(argv, input=input_text, capture_output=True, text=True,
                                    timeout=300, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise EvidenceRefused("command") from None
        (self.root / f"command-{self.sequence}.stdout").write_text(result.stdout)
        (self.root / f"command-{self.sequence}.stderr").write_text(result.stderr)
        need(result.returncode == 0, "command")
        return result.stdout

    def rows(self, statement: str) -> list[list[Any]]:
        # Role is the synthetic image superuser; read-only is the transaction, not role ACL.
        query = "BEGIN READ ONLY; SELECT COALESCE(json_agg(row_to_json(q)), '[]'::json) FROM ("
        query += statement + ") q; ROLLBACK;"
        raw = self.command(self.prefix + ["exec", "-T", "-e",
            "PGOPTIONS=-c default_transaction_read_only=on", "postgres-test", "psql",
            "-X", "-h", "127.0.0.1", "-U", "bizzi", "-d", "bizzi_test",
            "-v", "ON_ERROR_STOP=1", "-qAt", "-c", query])
        data = json.loads(raw)
        need(type(data) is list and all(type(row) is dict for row in data), "metadata")
        return [list(row.values()) for row in data]

    def inspect(self, service: str) -> dict[str, Any]:
        cid = self.command(self.prefix + ["ps", "-q", service]).strip()
        need(re.fullmatch(r"[0-9a-f]{64}", cid), "container")
        values = json.loads(self.command(["docker", "inspect", cid]))
        need(type(values) is list and len(values) == 1, "container")
        obj: dict[str, Any] = values[0]
        labels = obj["Config"]["Labels"]
        need(labels.get("com.docker.compose.project") == self.project and
             labels.get("com.docker.compose.service") == service, "container")
        need(obj["Id"] == cid and obj["State"]["Running"], "container")
        need(set(obj["NetworkSettings"]["Networks"]) == {self.project + "_default"}, "container")
        mounts = obj["Mounts"]
        if service == "postgres-test":
            need(obj["Config"]["Image"] == "postgres:18.4-alpine", "container")
            need(len(mounts) == 1 and mounts[0]["Type"] == "tmpfs" and
                 mounts[0]["Destination"] == "/var/lib/postgresql", "storage")
        else:
            need(mounts == [], "storage")
            forwarded = dict(item.split("=", 1) for item in obj["Config"]["Env"] if "=" in item)
            need(all(forwarded.get(k) == v for k, v in self.context.items()), "context")
            need(forwarded.get("SYNTHETIC_EXECUTION_PROFILE") == "ci_compose" and
                 forwarded.get("DATABASE_URL") ==
                 "postgresql+psycopg://bizzi:bizzi@postgres-test:5432/bizzi_test", "destination")
            need(not any(k.startswith("PG") or k in {"GITHUB_TOKEN", "GH_TOKEN"}
                         for k in forwarded), "context")
        return obj

    def collect(self) -> dict[str, object]:
        need(not self.command(self.prefix + ["ps", "-aq"]).strip(), "fresh-project")
        sha = self.command(["git", "--no-optional-locks", "rev-parse", "HEAD"]).strip()
        tree = self.command(["git", "--no-optional-locks", "rev-parse", "HEAD^{tree}"]).strip()
        need(sha == self.context["BIZZI_EVENT_HEAD_SHA"] and
             re.fullmatch(r"[0-9a-f]{40}", tree), "checkout")
        self.command(self.prefix + ["up", "-d", "--wait", "--wait-timeout", "180", "postgres-test"])
        db = self.inspect("postgres-test")
        need(self.rows(QUERIES["tables"]) == [], "fresh-schema")
        need(self.rows(QUERIES["identity"]) == [["bizzi_test", "bizzi"]], "destination")
        system = str(self.rows(QUERIES["system_identifier"])[0][0])
        address = self.rows(QUERIES["psql_address"])
        need(address == [["127.0.0.1", 5432]], "destination")
        self.command(
            self.prefix + ["up", "--build", "-d", "--wait", "--wait-timeout", "180", "api"]
        )
        self.inspect("api")
        need(self.inspect("postgres-test")["Id"] == db["Id"], "container")
        need(str(self.rows(QUERIES["system_identifier"])[0][0]) == system, "container")
        schema: dict[str, Any] = {key: self.rows(QUERIES[key]) for key in
                  ("columns", "indexes", "foreign_keys")}
        schema["tables"] = [v[0] for v in self.rows(QUERIES["tables"])]
        schema["revisions"] = [v[0] for v in self.rows(QUERIES["revisions"])]
        need(schema == EXPECTED_SCHEMA and canonical_schema(schema) == SCHEMA_SHA256, "schema")
        counts = {name: self.rows("SELECT count(*) FROM " + name)[0][0] for name in TABLES}
        need(all(type(v) is int and v == 0 for v in counts.values()), "rows")
        # Only status codes and fixed health shape are public, never raw response text.
        with urlopen("http://127.0.0.1:8000/health", timeout=10) as response:
            health = response.status
            need(json.loads(response.read(4096)) == {"status": "ok"}, "health")
        need(health == 200, "health")
        try:
            with urlopen(Request("http://127.0.0.1:8000/business-requests", data=b"{}",
                                 headers={"Content-Type": "application/json"}), timeout=10):
                raise EvidenceRefused("intake")
        except HTTPError as error:
            need(error.code == 404, "intake")
        summary: dict[str, Any] = {
            "status": "PASS", "reason": "verified", "repository": REPOSITORY,
            "event": self.context["GITHUB_EVENT_NAME"],
            "pr": (int(self.context["GITHUB_REF"].split("/")[2])
                   if self.context["GITHUB_EVENT_NAME"] == "pull_request" else None),
            "push_before": self.context["BIZZI_PUSH_BEFORE"] or None,
            "push_after": self.context["BIZZI_PUSH_AFTER"] or None,
            "push_forced": (self.context["BIZZI_PUSH_FORCED"] == "true"
                            if self.context["GITHUB_EVENT_NAME"] == "push" else None),
            "push_deleted": (self.context["BIZZI_PUSH_DELETED"] == "true"
                             if self.context["GITHUB_EVENT_NAME"] == "push" else None),
            "head_sha": sha, "checkout_sha": sha, "checkout_tree": tree,
            "run_id": int(self.env["GITHUB_RUN_ID"]),
            "attempt": int(self.env["GITHUB_RUN_ATTEMPT"]),
            "job": "compose-e2e", "runner_environment": "github-hosted",
            "image": "postgres:18.4-alpine", "container_id": db["Id"],
            "project": self.project, "network": self.project + "_default", "storage_kind": "tmpfs",
            "system_identifier": system, "host": "postgres-test", "port": 5432,
            "database": "bizzi_test", "role": "bizzi", "migration_revision": MIGRATION_REVISION,
            "schema_sha256": SCHEMA_SHA256, "schema_match": True, "table_counts": counts,
            "health_status": health, "intake_unavailable": True,
            "observed_utc": datetime.now(UTC).isoformat(),
            "disposal_basis": "github-hosted-vm-platform-disposal",
        }
        validate_summary(summary)
        self.command(["git", "--no-optional-locks", "diff", "--exit-code", "HEAD", "--"])
        (self.root / "PUBLIC_SUMMARY.json").write_text(json.dumps(summary, sort_keys=True) + "\n")
        return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    try:
        summary = Collector(args.evidence, dict(os.environ)).collect()
    except EvidenceRefused as error:
        # Select an exact closed code, never echo unrecognised exception text.
        reason = str(error) if str(error) in FAILURE_REASONS else "unexpected"
        print(json.dumps({"status": "FAIL", "reason": reason}))
        return 1
    except Exception:
        print(json.dumps({"status": "FAIL", "reason": "unexpected"}))
        return 1
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
