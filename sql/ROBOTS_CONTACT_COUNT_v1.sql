-- ROBOTS_CONTACT_COUNT_v1.sql (genie helper, 25 Dec 2026, board row 1003). NOT RUN. The Director runs it after telling Imran.
-- One NEW function, no table, row, token or old function is touched. Safe to run twice.
-- It returns ONE number: how many contact form messages (contact_messages) came in on one UTC day. Never a name, address or text.
-- Same read token as ops_funnel_daily (the secret FUNNEL_READ_TOKEN of the robots repo).
-- Undo: drop function if exists public.ops_contact_count(text, date);
--
-- Check BEFORE (the table must have the column created_at; expected: 1 row):
--   select data_type from information_schema.columns
--   where table_schema = 'public' and table_name = 'contact_messages' and column_name = 'created_at';

create or replace function public.ops_contact_count(p_token text, p_day date)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
begin
  if p_token is null or length(p_token) < 32 or not exists (
       select 1 from public.ops_read_tokens t
       where t.name = 'funnel_read'
         and t.token_hash = encode(sha256(convert_to(p_token, 'UTF8')), 'hex')) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return (select count(*) from public.contact_messages m
          where m.created_at >= (p_day::timestamp at time zone 'utc')
            and m.created_at < ((p_day + 1)::timestamp at time zone 'utc'));
end;
$$;

-- Supabase gives EXECUTE on new functions to anon and authenticated by default, on top of PUBLIC: take all three away first.
revoke all on function public.ops_contact_count(text, date) from public, anon, authenticated;
grant execute on function public.ops_contact_count(text, date) to anon, service_role;
