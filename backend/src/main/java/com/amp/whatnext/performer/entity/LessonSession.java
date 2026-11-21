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
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Getter
@Entity
@Table(name = "lesson_sessions")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class LessonSession extends BaseEntity {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "ai_session_id", nullable = false, length = 50)
    private String aiSessionId;

    @Column(nullable = false, length = 50)
    private String skillId;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "user_id", nullable = false)
    private User user;

    private LessonSession(String aiSessionId, String skillId, User user) {
        this.aiSessionId = aiSessionId;
        this.skillId = skillId;
        this.user = user;
    }

    public static LessonSession start(String aiSessionId, String skillId, User user) {
        return new LessonSession(aiSessionId, skillId, user);
    }
}
