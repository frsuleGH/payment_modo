-- disable modo payment provider
UPDATE payment_provider
   SET modo_username = NULL,
       modo_password = NULL,
       modo_access_token = NULL,
       modo_access_token_expiry = NULL,
       modo_jwks = NULL,
       modo_jwks_date = NULL;
