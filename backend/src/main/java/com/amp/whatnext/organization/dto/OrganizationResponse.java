package com.amp.whatnext.organization.dto;

import com.amp.whatnext.organization.entity.Organization;

public record OrganizationResponse(String id, String name) {
    public static OrganizationResponse from(Organization organization) {
        return new OrganizationResponse(String.valueOf(organization.getId()), organization.getName());
    }
}
