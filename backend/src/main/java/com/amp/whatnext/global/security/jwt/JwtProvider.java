package com.amp.whatnext.global.security.jwt;

import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.user.entity.Role;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import org.springframework.stereotype.Component;

import javax.crypto.SecretKey;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.util.Date;
import java.util.Optional;

@Component
public class JwtProvider {
    private static final String ROLE_CLAIM = "role";
    private static final String ORGANIZATION_CLAIM = "organizationId";

    private final SecretKey key;
    private final Duration accessTokenValidity;

    public JwtProvider(JwtProperties properties) {
        this.key = Keys.hmacShaKeyFor(properties.secret().getBytes(StandardCharsets.UTF_8));
        this.accessTokenValidity = properties.accessTokenValidity();
    }

    public String issue(AuthUser authUser) {
        Instant now = Instant.now();
        return Jwts.builder()
                .subject(String.valueOf(authUser.userId()))
                .claim(ROLE_CLAIM, authUser.role().name())
                .claim(ORGANIZATION_CLAIM, String.valueOf(authUser.organizationId()))
                .issuedAt(Date.from(now))
                .expiration(Date.from(now.plus(accessTokenValidity)))
                .signWith(key)
                .compact();
    }

    public Optional<AuthUser> parse(String token) {
        try {
            Claims claims = Jwts.parser().verifyWith(key).build().parseSignedClaims(token).getPayload();
            return Optional.of(new AuthUser(
                    Long.valueOf(claims.getSubject()),
                    Role.valueOf(claims.get(ROLE_CLAIM, String.class)),
                    Long.valueOf(claims.get(ORGANIZATION_CLAIM, String.class))
            ));
        } catch (JwtException | IllegalArgumentException exception) {
            return Optional.empty();
        }
    }
}
