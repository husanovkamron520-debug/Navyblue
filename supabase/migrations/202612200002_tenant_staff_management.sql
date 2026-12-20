-- Complete staff management for the tenant workspace.
-- The API uses service_role only; every function independently re-checks the
-- active actor membership and enforces owner/admin boundaries.
create or replace function public.sc_update_company_member_role(
  p_company_id uuid,
  p_actor_telegram_id bigint,
  p_target_telegram_id bigint,
  p_role text
) returns void
language plpgsql
security definer
set search_path to 'public', 'pg_temp'
as $function$
declare
  v_actor_role text;
  v_target_role text;
begin
  if p_actor_telegram_id is null or p_actor_telegram_id <= 0
     or p_target_telegram_id is null or p_target_telegram_id <= 0
     or p_role is null
     or p_role not in ('admin','warehouse','purchasing','transport','sales','viewer') then
    raise exception 'invalid_member_role_parameters';
  end if;

  select role into v_actor_role
  from public.sc_company_members
  where company_id = p_company_id
    and telegram_user_id = p_actor_telegram_id
    and status = 'active'
  for update;

  if v_actor_role is null or v_actor_role not in ('owner','admin') then
    raise exception 'permission_denied';
  end if;

  select role into v_target_role
  from public.sc_company_members
  where company_id = p_company_id
    and telegram_user_id = p_target_telegram_id
  for update;

  if v_target_role is null or v_target_role = 'owner' then
    raise exception 'target_member_not_manageable';
  end if;
  if v_actor_role = 'admin' and (v_target_role = 'admin' or p_role = 'admin') then
    raise exception 'permission_denied';
  end if;

  update public.sc_company_members
  set role = p_role
  where company_id = p_company_id
    and telegram_user_id = p_target_telegram_id;
end;
$function$;

create or replace function public.sc_set_company_member_status(
  p_company_id uuid,
  p_actor_telegram_id bigint,
  p_target_telegram_id bigint,
  p_status text
) returns void
language plpgsql
security definer
set search_path to 'public', 'pg_temp'
as $function$
declare
  v_actor_role text;
  v_target_role text;
begin
  if p_actor_telegram_id is null or p_actor_telegram_id <= 0
     or p_target_telegram_id is null or p_target_telegram_id <= 0
     or p_status is null or p_status not in ('active','suspended') then
    raise exception 'invalid_member_status_parameters';
  end if;
  if p_actor_telegram_id = p_target_telegram_id then
    raise exception 'self_suspension_not_allowed';
  end if;

  select role into v_actor_role
  from public.sc_company_members
  where company_id = p_company_id
    and telegram_user_id = p_actor_telegram_id
    and status = 'active'
  for update;

  if v_actor_role is null or v_actor_role not in ('owner','admin') then
    raise exception 'permission_denied';
  end if;

  select role into v_target_role
  from public.sc_company_members
  where company_id = p_company_id
    and telegram_user_id = p_target_telegram_id
  for update;

  if v_target_role is null or v_target_role = 'owner' then
    raise exception 'target_member_not_manageable';
  end if;
  if v_actor_role = 'admin' and v_target_role = 'admin' then
    raise exception 'permission_denied';
  end if;

  update public.sc_company_members
  set status = p_status
  where company_id = p_company_id
    and telegram_user_id = p_target_telegram_id;
end;
$function$;

revoke all on function public.sc_update_company_member_role(uuid,bigint,bigint,text) from public, anon, authenticated;
revoke all on function public.sc_set_company_member_status(uuid,bigint,bigint,text) from public, anon, authenticated;
grant execute on function public.sc_update_company_member_role(uuid,bigint,bigint,text) to service_role;
grant execute on function public.sc_set_company_member_status(uuid,bigint,bigint,text) to service_role;
