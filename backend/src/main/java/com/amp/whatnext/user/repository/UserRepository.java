package com.amp.whatnext.user.repository;

import com.amp.whatnext.user.entity.Role;
import com.amp.whatnext.user.entity.User;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;

public interface UserRepository extends JpaRepository<User, Long> {
    @EntityGraph(attributePaths = "organization")
    Optional<User> findByEmail(String email);

    @EntityGraph(attributePaths = "organization")
    Optional<User> findWithOrganizationById(Long id);

    boolean existsByEmail(String email);

    @Query("select user.id from User user where user.organization.id = :organizationId and user.role = :role")
    List<Long> findIdsByOrganizationIdAndRole(@Param("organizationId") Long organizationId, @Param("role") Role role);
}
