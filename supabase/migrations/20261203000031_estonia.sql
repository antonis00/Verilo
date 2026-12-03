-- Estonia, for ERR News. The list matches registry.py (REGION_OF) and apps/web/lib/regions.ts.
alter table public.sources drop constraint sources_country_check;
alter table public.sources add constraint sources_country_check check (country in (
  'US', 'CA', 'GB', 'IE', 'DE', 'FR', 'BE', 'UA', 'NL', 'IT', 'ES', 'PL', 'EE', 'QA', 'AE', 'SA',
  'IL', 'TR', 'ZA', 'KE', 'NG', 'GH', 'IN', 'PK', 'BD', 'LK', 'JP', 'KR', 'HK', 'TW', 'SG', 'PH',
  'MY', 'ID', 'TH', 'AU', 'NZ', 'MX', 'BR', 'AR', 'CO', 'INT'));
