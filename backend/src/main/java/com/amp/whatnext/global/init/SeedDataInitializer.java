package com.amp.whatnext.global.init;

import com.amp.whatnext.organization.entity.Organization;
import com.amp.whatnext.organization.repository.OrganizationRepository;
import com.amp.whatnext.user.entity.Role;
import com.amp.whatnext.user.entity.User;
import com.amp.whatnext.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(name = "app.seed.enabled", havingValue = "true")
public class SeedDataInitializer implements ApplicationRunner {
    private static final String SEED_PASSWORD = "1234";

    private final OrganizationRepository organizationRepository;
    private final UserRepository userRepository;
    private final PasswordEncoder passwordEncoder;

    private record SeedOrganization(String code, String name, List<SeedUser> users) {
    }

    private record SeedUser(String name, String email, Role role) {
    }

    private static final List<SeedOrganization> SEEDS = List.of(
            new SeedOrganization("HSU-LAB01", "한성대 메이커랩", List.of(
                    new SeedUser("김전수", "expert@hsu.ac.kr", Role.EXPERT),
                    new SeedUser("이수행", "performer@hsu.ac.kr", Role.PERFORMER))),
            new SeedOrganization("OTHER-LAB01", "타 조직 검증용 랩", List.of(
                    new SeedUser("박전수", "expert@other.ac.kr", Role.EXPERT),
                    new SeedUser("최수행", "performer@other.ac.kr", Role.PERFORMER)))
    );

    @Override
    @Transactional
    public void run(ApplicationArguments args) {
        SEEDS.forEach(this::seed);
    }

    private void seed(SeedOrganization seed) {
        Organization organization = organizationRepository.findByCode(seed.code())
                .orElseGet(() -> organizationRepository.save(Organization.create(seed.code(), seed.name())));
        seed.users().stream()
                .filter(user -> !userRepository.existsByEmail(user.email()))
                .map(user -> User.create(
                        user.name(), user.email(), passwordEncoder.encode(SEED_PASSWORD), user.role(), organization))
                .forEach(userRepository::save);
    }
}
