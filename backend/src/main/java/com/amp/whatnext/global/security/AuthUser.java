package com.amp.whatnext.global.security;

import com.amp.whatnext.user.entity.Role;
import com.amp.whatnext.user.entity.User;

public record AuthUser(Long userId, Role role, Long organizationId) {
    public static AuthUser from(User user) {
        return new AuthUser(user.getId(), user.getRole(), user.getOrganization().getId());
    }
}
