package com.amp.whatnext.expert.entity;

import com.amp.whatnext.global.entity.BaseEntity;
import com.amp.whatnext.organization.entity.Organization;
import com.amp.whatnext.user.entity.User;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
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
@Table(name = "expert_works")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ExpertWork extends BaseEntity {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, unique = true)
    private String jobId;

    @Column(nullable = false)
    private String skillId;

    @Column(length = 1000)
    private String title;

    @Column(length = 1000)
    private String equipment;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "user_id", nullable = false)
    private User user;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "organization_id", nullable = false)
    private Organization organization;

    public static ExpertWork create(String jobId, String skillId, String title, String equipment,
                                    User user, Organization organization) {
        ExpertWork work = new ExpertWork();
        work.jobId = jobId;
        work.skillId = skillId;
        work.title = title;
        work.equipment = equipment;
        work.user = user;
        work.organization = organization;
        return work;
    }
}
