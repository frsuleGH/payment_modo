-- disable modo payment provider and drop everything that ties the copy to the original environment
UPDATE payment_provider
   SET modo_username = NULL,
       modo_password = NULL,
       modo_access_token = NULL,
       modo_access_token_expiry = NULL,
       modo_jwks = NULL,
       modo_jwks_date = NULL,
       modo_cache_key = NULL;

UPDATE payment_provider
   SET state = 'disabled'
 WHERE code = 'modo';
