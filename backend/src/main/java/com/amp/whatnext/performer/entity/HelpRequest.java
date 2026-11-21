package com.amp.whatnext.performer.entity;

import com.amp.whatnext.global.entity.BaseEntity;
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
import jakarta.persistence.UniqueConstraint;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Getter
@Entity
@Table(name = "help_requests",
        uniqueConstraints = @UniqueConstraint(columnNames = {"user_id", "ai_request_id"}))
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class HelpRequest extends BaseEntity {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "ai_request_id", nullable = false, length = 50)
    private String aiRequestId;

    @Column(nullable = false, length = 50)
    private String skillId;

    @Column(length = 20)
    private String stepId;

    @Column(nullable = false, length = 1000)
    private String question;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "user_id", nullable = false)
    private User user;

    private HelpRequest(String aiRequestId, String skillId, String stepId, String question, User user) {
        this.aiRequestId = aiRequestId;
        this.skillId = skillId;
        this.stepId = stepId;
        this.question = question;
        this.user = user;
    }

    public static HelpRequest create(String aiRequestId, String skillId, String stepId, String question, User user) {
        return new HelpRequest(aiRequestId, skillId, stepId, question, user);
    }
}
