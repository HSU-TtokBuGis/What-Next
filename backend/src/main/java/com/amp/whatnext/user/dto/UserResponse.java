package com.amp.whatnext.user.dto;

import com.amp.whatnext.organization.dto.OrganizationResponse;
import com.amp.whatnext.user.entity.Role;
import com.amp.whatnext.user.entity.User;

public record UserResponse(String id, String name, String email, Role role, OrganizationResponse organization) {
    public static UserResponse from(User user) {
        return new UserResponse(
                String.valueOf(user.getId()),
                user.getName(),
                user.getEmail(),
                user.getRole(),
                OrganizationResponse.from(user.getOrganization())
        );
    }
}
