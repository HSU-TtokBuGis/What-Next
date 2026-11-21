package com.amp.whatnext.global.security;

import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.response.code.ErrorResponseCode;
import com.amp.whatnext.global.security.jwt.JwtAuthenticationFilter;
import com.amp.whatnext.global.security.jwt.JwtProvider;
import com.amp.whatnext.user.entity.Role;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.config.Customizer;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.crypto.factory.PasswordEncoderFactories;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import org.springframework.web.servlet.HandlerExceptionResolver;

@Configuration
public class SecurityConfig {
    private static final String[] PUBLIC_PATHS = {
            "/api/auth/**",
            "/api/skills/*/steps/*/reference.jpg",
            "/api/skills/*/steps/*/before.jpg",
            "/api/skills/*/clip/*",
            "/api/expert/skills/*/steps/*/reference.jpg",
            "/error"
    };

    private final HandlerExceptionResolver exceptionResolver;

    public SecurityConfig(@Qualifier("handlerExceptionResolver") HandlerExceptionResolver exceptionResolver) {
        this.exceptionResolver = exceptionResolver;
    }

    @Bean
    public SecurityFilterChain securityFilterChain(HttpSecurity http, JwtProvider jwtProvider) throws Exception {
        return http
                .csrf(AbstractHttpConfigurer::disable)
                .formLogin(AbstractHttpConfigurer::disable)
                .httpBasic(AbstractHttpConfigurer::disable)
                .cors(Customizer.withDefaults())
                .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .authorizeHttpRequests(auth -> auth
                        .requestMatchers(PUBLIC_PATHS).permitAll()
                        .requestMatchers("/api/performer/**").hasRole(Role.PERFORMER.name())
                        .requestMatchers("/api/expert/**").hasRole(Role.EXPERT.name())
                        .anyRequest().authenticated())
                .exceptionHandling(handler -> handler
                        .authenticationEntryPoint((request, response, exception) -> exceptionResolver.resolveException(
                                request, response, null, new BaseException(ErrorResponseCode.UNAUTHORIZED_REQUEST)))
                        .accessDeniedHandler((request, response, exception) -> exceptionResolver.resolveException(
                                request, response, null, new BaseException(ErrorResponseCode.ACCESS_DENIED_REQUEST))))
                .addFilterBefore(new JwtAuthenticationFilter(jwtProvider), UsernamePasswordAuthenticationFilter.class)
                .build();
    }

    @Bean
    public PasswordEncoder passwordEncoder() {
        return PasswordEncoderFactories.createDelegatingPasswordEncoder();
    }
}
