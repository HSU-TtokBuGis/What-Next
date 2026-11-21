package com.amp.whatnext.performer.repository;

import com.amp.whatnext.performer.entity.LessonSession;
import org.springframework.data.jpa.repository.JpaRepository;

public interface LessonSessionRepository extends JpaRepository<LessonSession, Long> {
}
