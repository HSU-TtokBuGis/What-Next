package com.amp.whatnext.user.entity;

import com.amp.whatnext.global.entity.BaseEntity;
import com.amp.whatnext.organization.entity.Organization;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Getter
@Entity
@Table(name = "users")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class User extends BaseEntity {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, length = 30)
    private String name;

    @Column(nullable = false, unique = true, length = 100)
    private String email;

    @Column(nullable = false)
    private String password;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private Role role;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "organization_id", nullable = false)
    private Organization organization;

    private User(String name, String email, String encodedPassword, Role role, Organization organization) {
        this.name = name;
        this.email = email;
        this.password = encodedPassword;
        this.role = role;
        this.organization = organization;
    }

    public static User create(String name, String email, String encodedPassword, Role role, Organization organization) {
        return new User(name, email, encodedPassword, role, organization);
    }

    public boolean belongsTo(Long organizationId) {
        return organization.getId().equals(organizationId);
    }

    public boolean hasRole(Role role) {
        return this.role == role;
    }
}
