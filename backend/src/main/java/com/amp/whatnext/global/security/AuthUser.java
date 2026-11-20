package com.amp.whatnext.global.security;

import com.amp.whatnext.user.entity.Role;

public record AuthUser(Long userId, Role role, Long organizationId) {
}
