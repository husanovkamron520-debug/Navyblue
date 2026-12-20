-- Retail cashier/sales role. Existing roles and memberships remain unchanged.
alter table public.sc_company_members
  drop constraint if exists sc_company_members_role_check;
alter table public.sc_company_members
  add constraint sc_company_members_role_check
  check (role = any (array['owner','admin','warehouse','purchasing','transport','sales','viewer']::text[]));

alter table public.sc_company_invites
  drop constraint if exists sc_company_invites_role_check;
alter table public.sc_company_invites
  add constraint sc_company_invites_role_check
  check (role = any (array['admin','warehouse','purchasing','transport','sales','viewer']::text[]));

create or replace function public.sc_create_company_invite(
  p_company_id uuid,
  p_actor_telegram_id bigint,
  p_code_hash text,
  p_role text,
  p_expires_at timestamp with time zone,
  p_max_uses integer default 1
) returns uuid
language plpgsql
security definer
set search_path to 'public', 'pg_temp'
as $function$
declare
  v_role text;
  v_id uuid;
begin
  if p_actor_telegram_id is null or p_actor_telegram_id <= 0
     or p_code_hash is null or p_code_hash !~ '^[a-f0-9]{64}$'
     or p_role is null or p_role not in ('admin','warehouse','purchasing','transport','sales','viewer')
     or p_expires_at is null or p_expires_at <= now()
     or p_max_uses is null or p_max_uses not between 1 and 100 then
    raise exception 'invalid_invite_parameters';
  end if;

  select role into v_role
  from public.sc_company_members
  where company_id = p_company_id
    and telegram_user_id = p_actor_telegram_id
    and status = 'active'
  for update;

  if v_role is null or v_role not in ('owner','admin') then
    raise exception 'permission_denied';
  end if;
  if p_role = 'admin' and v_role <> 'owner' then
    raise exception 'permission_denied';
  end if;

  insert into public.sc_company_invites(
    company_id, code_hash, role, created_by_telegram_id, expires_at, max_uses
  ) values (
    p_company_id, p_code_hash, p_role, p_actor_telegram_id, p_expires_at, p_max_uses
  ) returning id into v_id;

  return v_id;
end;
$function$;

revoke all on function public.sc_create_company_invite(uuid,bigint,text,text,timestamptz,integer) from public, anon, authenticated;
grant execute on function public.sc_create_company_invite(uuid,bigint,text,text,timestamptz,integer) to service_role;
