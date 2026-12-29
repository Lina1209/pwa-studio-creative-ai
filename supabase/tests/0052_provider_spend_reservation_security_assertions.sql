-- Verify provider spend reservation is exposed only through the audited SECURITY DEFINER RPC.
-- This test inspects privileges and function metadata; it does not alter budget values.
DO $body$
DECLARE
  v_function oid;
  v_security_definer boolean;
  v_owner text;
  v_search_path text[];
BEGIN
  SELECT p.oid, p.prosecdef, r.rolname, p.proconfig
    INTO v_function, v_security_definer, v_owner, v_search_path
  FROM pg_proc p
  JOIN pg_namespace n ON n.oid = p.pronamespace
  JOIN pg_roles r ON r.oid = p.proowner
  WHERE n.nspname = 'public'
    AND p.proname = 'reserve_studio_provider_spend'
    AND pg_get_function_identity_arguments(p.oid) =
      'p_provider text, p_quote_id uuid, p_owner_id uuid, p_amount_usd numeric';

  IF v_function IS NULL THEN
    RAISE EXCEPTION 'provider_spend_reservation_rpc_missing';
  END IF;
  IF NOT v_security_definer THEN
    RAISE EXCEPTION 'provider_spend_reservation_rpc_not_security_definer';
  END IF;
  IF v_owner <> 'postgres' THEN
    RAISE EXCEPTION 'provider_spend_reservation_rpc_owner_unexpected: %', v_owner;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM unnest(coalesce(v_search_path, ARRAY[]::text[])) AS setting
    WHERE setting IN ('search_path=', 'search_path=""')
  ) THEN
    RAISE EXCEPTION 'provider_spend_reservation_rpc_search_path_not_empty: %', v_search_path;
  END IF;

  IF NOT has_function_privilege('service_role', v_function, 'EXECUTE') THEN
    RAISE EXCEPTION 'service_role_cannot_execute_provider_spend_rpc';
  END IF;
  IF has_function_privilege('anon', v_function, 'EXECUTE')
     OR has_function_privilege('authenticated', v_function, 'EXECUTE')
     OR EXISTS (
       SELECT 1
       FROM pg_proc p,
            LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
       WHERE p.oid = v_function AND a.grantee = 0 AND a.privilege_type = 'EXECUTE'
     ) THEN
    RAISE EXCEPTION 'provider_spend_rpc_exposed_to_client_role';
  END IF;

  IF NOT has_table_privilege('service_role', 'public.studio_provider_budgets', 'SELECT') THEN
    RAISE EXCEPTION 'service_role_budget_select_missing';
  END IF;
  IF has_table_privilege('service_role', 'public.studio_provider_budgets', 'UPDATE') THEN
    RAISE EXCEPTION 'service_role_direct_budget_update_must_remain_revoked';
  END IF;
END
$body$;
